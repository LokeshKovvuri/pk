import json
import time

from fastapi import APIRouter, Depends, Query, WebSocket, WebSocketDisconnect
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import SessionLocal, get_db
from ..deps import blocked_between, current_user, membership
from ..models import Friendship, Message, User
from ..schemas import MessageIn, MessageOut
from ..security import decode_token
from ..ws import manager

router = APIRouter(tags=["chat"])
_calls: dict[int, tuple[int, int, str, float, bool]] = {}


@router.get("/chats/{fid}/messages", response_model=list[MessageOut])
def messages(fid: int, after: int = Query(0, ge=0), user: User = Depends(current_user), db: Session = Depends(get_db)):
    membership(db, user, fid)
    rows = db.scalars(select(Message).where(Message.friendship_id == fid, Message.id > after)
                      .order_by(Message.id.desc()).limit(200)).all()
    return list(reversed(rows))


@router.post("/chats/{fid}/messages", response_model=MessageOut, status_code=201)
async def send(fid: int, data: MessageIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    f = membership(db, user, fid)
    m = Message(friendship_id=fid, sender_id=user.id, text=data.text.strip())
    db.add(m)
    db.commit()
    out = MessageOut.model_validate(m).model_dump(mode="json")
    await manager.send([f.user_a_id, f.user_b_id], {"type": "message", "message": out})
    return m


async def ws_endpoint(ws: WebSocket, token: str = ""):
    uid = decode_token(token)
    if uid is None:
        await ws.close(code=4401)
        return
    with SessionLocal() as db:
        user = db.get(User, uid)
        if not user or user.is_suspended:
            await ws.close(code=4401)
            return
    await manager.connect(uid, ws)
    window_start, received = time.monotonic(), 0
    try:
        while True:
            raw = await ws.receive_text()
            now = time.monotonic()
            if now - window_start >= 60:
                window_start, received = now, 0
            received += 1
            if received > 90 or len(raw) > 100_000:
                await ws.close(code=1008)
                return
            try:
                event = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if not isinstance(event, dict) or event.get("type") not in {
                "call_invite", "call_accept", "call_decline", "call_signal", "call_end"
            }:
                continue
            friendship_id = event.get("friendship_id")
            if not isinstance(friendship_id, int):
                continue
            with SessionLocal() as db:
                friendship = db.get(Friendship, friendship_id)
                if not friendship or uid not in (friendship.user_a_id, friendship.user_b_id):
                    continue
                peer_id = friendship.user_b_id if friendship.user_a_id == uid else friendship.user_a_id
                if blocked_between(db, uid, peer_id):
                    continue
                peer = db.get(User, peer_id)
                if not peer or peer.is_suspended:
                    continue
                if event["type"] == "call_invite" and event.get("mode") not in {"audio", "video"}:
                    continue
                if event["type"] in {"call_accept", "call_decline", "call_end"} and event.get("mode") not in {None, "audio", "video"}:
                    continue
                if event["type"] == "call_signal":
                    signal = event.get("signal")
                    if not isinstance(signal, dict) or signal.get("type") not in {"offer", "answer", "candidate"}:
                        continue
                call = _calls.get(friendship_id)
                if call and call[3] <= now:
                    _calls.pop(friendship_id, None)
                    call = None
                if (event["type"] in {"call_accept", "call_decline", "call_end"} and call
                        and event.get("mode") not in {None, call[2]}):
                    continue
                if event["type"] == "call_invite":
                    if call:
                        await ws.send_json({
                            "type": "call_error", "friendship_id": friendship_id,
                            "message": "A call with this friend is already in progress.",
                        })
                        continue
                    if not manager.conns.get(peer_id):
                        await ws.send_json({
                            "type": "call_error", "friendship_id": friendship_id,
                            "message": "Your friend is offline. They need to be connected to receive a call.",
                        })
                        continue
                    call = (uid, peer_id, event["mode"], now + 120, False)
                    _calls[friendship_id] = call
                elif event["type"] == "call_accept":
                    if not call or call[0] != peer_id or call[1] != uid or call[4]:
                        continue
                    call = (call[0], call[1], call[2], now + 3600, True)
                    _calls[friendship_id] = call
                elif event["type"] == "call_decline":
                    if not call or call[0] != peer_id or call[1] != uid or call[4]:
                        continue
                    _calls.pop(friendship_id, None)
                elif event["type"] == "call_end":
                    if not call or uid not in call[:2]:
                        continue
                    _calls.pop(friendship_id, None)
                elif event["type"] == "call_signal":
                    if not call or not call[4]:
                        continue
                    if signal["type"] == "offer" and uid != call[0]:
                        continue
                    if signal["type"] == "answer" and uid != call[1]:
                        continue
                await manager.send([peer_id], {
                    "type": event["type"],
                    "friendship_id": friendship_id,
                    "from_id": uid,
                    **({"mode": call[2]} if event["type"] in {"call_invite", "call_accept", "call_decline", "call_end"} and call else {}),
                    **({"signal": event["signal"]} if event["type"] == "call_signal" else {}),
                })
    except WebSocketDisconnect:
        pass
    finally:
        manager.disconnect(uid, ws)
        for friendship_id, call in list(_calls.items()):
            if uid in call[:2]:
                _calls.pop(friendship_id, None)
                peer_id = call[1] if call[0] == uid else call[0]
                await manager.send([peer_id], {"type": "call_end", "friendship_id": friendship_id,
                                               "from_id": uid, "mode": call[2]})
