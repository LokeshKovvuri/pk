from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import blocked_between, current_user, friendship_between, membership, pair_ids
from ..models import (AccountabilityGroup, Block, ChatAttachment, Follow, Friendship, FriendRequest,
                      GroupMembership, Message, Post, Report, SharedPromise, User)
from ..schemas import BlockIn, FriendOut, ReportIn, RequestOut, RequestsOut, UserOut, UserProfileOut, UsernameIn

router = APIRouter(tags=["friends"])


def _users(db: Session, ids: set[int]) -> dict[int, User]:
    return {u.id: u for u in db.scalars(select(User).where(User.id.in_(ids))).all()} if ids else {}


def _drop_friendship(db: Session, f: Friendship) -> None:
    db.execute(delete(ChatAttachment).where(ChatAttachment.friendship_id == f.id))
    db.execute(delete(Message).where(Message.friendship_id == f.id))
    db.execute(delete(SharedPromise).where(SharedPromise.friendship_id == f.id))
    pair = {f.user_a_id, f.user_b_id}
    memberships = db.scalars(select(GroupMembership).where(GroupMembership.user_id.in_(pair))).all()
    groups_by_user: dict[int, set[int]] = {uid: set() for uid in pair}
    for row in memberships:
        if row.status == "accepted":
            groups_by_user[row.user_id].add(row.group_id)
        elif row.invited_by_id in pair:
            db.delete(row)
    shared_group_ids = groups_by_user[f.user_a_id] & groups_by_user[f.user_b_id]
    if shared_group_ids:
        owners = dict(db.execute(select(AccountabilityGroup.id, AccountabilityGroup.owner_id)
                                 .where(AccountabilityGroup.id.in_(shared_group_ids))).all())
        for row in memberships:
            if row.group_id in shared_group_ids and row.user_id != owners[row.group_id]:
                db.delete(row)
    db.delete(f)


def _profile_out(db: Session, viewer: User, target: User) -> UserProfileOut:
    follower_count = db.scalar(select(func.count()).select_from(Follow).where(Follow.followed_id == target.id)) or 0
    following_count = db.scalar(select(func.count()).select_from(Follow).where(Follow.follower_id == target.id)) or 0
    is_following = db.scalar(select(Follow.id).where(
        Follow.follower_id == viewer.id, Follow.followed_id == target.id
    )) is not None
    return UserProfileOut(
        id=target.id,
        username=target.username,
        name=target.name,
        status=target.status,
        bio=target.bio,
        avatar_content_type=target.avatar_content_type,
        follower_count=follower_count,
        following_count=following_count,
        is_following=is_following,
    )


@router.get("/users/search", response_model=UserProfileOut)
def search(username: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    found = db.scalar(select(User).where(User.username == username.strip().lower()))
    if not found or found.id == user.id or blocked_between(db, user.id, found.id):
        raise HTTPException(404, "No one has that username.")
    return _profile_out(db, user, found)


@router.get("/users/{uid}/avatar")
def get_avatar(uid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    target = db.get(User, uid)
    if not target or blocked_between(db, user.id, uid) or not target.avatar_data or not target.avatar_content_type:
        raise HTTPException(404, "Profile picture not found.")
    return Response(
        content=target.avatar_data,
        media_type=target.avatar_content_type,
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
    )


def _visible_follow_list(db: Session, viewer: User, target_id: int, follower_list: bool) -> list[UserOut]:
    target = db.get(User, target_id)
    if not target or blocked_between(db, viewer.id, target_id):
        raise HTTPException(404, "Profile not found.")
    field = Follow.followed_id if follower_list else Follow.follower_id
    other_field = Follow.follower_id if follower_list else Follow.followed_id
    ids = db.scalars(select(other_field).where(field == target_id).order_by(Follow.created_at)).all()
    users = _users(db, set(ids))
    return [UserOut.model_validate(users[uid]) for uid in ids if uid in users and not blocked_between(db, viewer.id, uid)]


@router.get("/users/{uid}/followers", response_model=list[UserOut])
def followers(uid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _visible_follow_list(db, user, uid, True)


@router.get("/users/{uid}/following", response_model=list[UserOut])
def following(uid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _visible_follow_list(db, user, uid, False)


@router.post("/users/{uid}/follow", status_code=201)
def follow(uid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    target = db.get(User, uid)
    if not target or uid == user.id or blocked_between(db, user.id, uid):
        raise HTTPException(404, "Profile not found.")
    if not db.scalar(select(Follow.id).where(Follow.follower_id == user.id, Follow.followed_id == uid)):
        db.add(Follow(follower_id=user.id, followed_id=uid))
        db.commit()
    return {"following": True}


@router.delete("/users/{uid}/follow", status_code=204)
def unfollow(uid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not db.get(User, uid) or blocked_between(db, user.id, uid):
        raise HTTPException(404, "Profile not found.")
    db.execute(delete(Follow).where(Follow.follower_id == user.id, Follow.followed_id == uid))
    db.commit()


@router.get("/friends", response_model=list[FriendOut])
def friends(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Friendship).where(or_(Friendship.user_a_id == user.id, Friendship.user_b_id == user.id))).all()
    others = {f.id: (f.user_b_id if f.user_a_id == user.id else f.user_a_id) for f in rows}
    users = _users(db, set(others.values()))
    return [FriendOut(friendship_id=f.id, user=UserOut.model_validate(users[others[f.id]])) for f in rows]


@router.get("/friends/requests", response_model=RequestsOut)
def requests(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(FriendRequest).where(or_(FriendRequest.from_id == user.id, FriendRequest.to_id == user.id))).all()
    users = _users(db, {r.from_id for r in rows} | {r.to_id for r in rows})
    incoming = [RequestOut(id=r.id, user=UserOut.model_validate(users[r.from_id])) for r in rows
                if r.to_id == user.id and not blocked_between(db, user.id, r.from_id)]
    outgoing = [RequestOut(id=r.id, user=UserOut.model_validate(users[r.to_id])) for r in rows if r.from_id == user.id]
    return RequestsOut(incoming=incoming, outgoing=outgoing)


@router.post("/friends/requests", status_code=201)
def send_request(data: UsernameIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    other = db.scalar(select(User).where(User.username == data.username.strip().lower()))
    if not other or other.id == user.id or blocked_between(db, user.id, other.id):
        raise HTTPException(404, "No one has that username.")
    if friendship_between(db, user.id, other.id):
        raise HTTPException(409, "You are already friends.")
    if db.scalar(select(FriendRequest.id).where(FriendRequest.from_id == other.id, FriendRequest.to_id == user.id)):
        raise HTTPException(409, "They already sent you a request. Accept it in Friends.")
    if db.scalar(select(FriendRequest.id).where(FriendRequest.from_id == user.id, FriendRequest.to_id == other.id)):
        raise HTTPException(409, "Request already sent.")
    db.add(FriendRequest(from_id=user.id, to_id=other.id))
    db.commit()
    return {"ok": True}


@router.post("/friends/requests/{rid}/accept", response_model=FriendOut)
def accept(rid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    r = db.get(FriendRequest, rid)
    if not r or r.to_id != user.id or blocked_between(db, user.id, r.from_id):
        raise HTTPException(404, "Request not found")
    a, b = pair_ids(r.from_id, r.to_id)
    f = friendship_between(db, a, b) or Friendship(user_a_id=a, user_b_id=b)
    db.add(f)
    db.delete(r)
    db.commit()
    return FriendOut(friendship_id=f.id, user=UserOut.model_validate(db.get(User, r.from_id)))


@router.delete("/friends/requests/{rid}", status_code=204)
def drop_request(rid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    r = db.get(FriendRequest, rid)
    if not r or user.id not in (r.from_id, r.to_id):
        raise HTTPException(404, "Request not found")
    db.delete(r)
    db.commit()


@router.delete("/friends/{fid}", status_code=204)
def unfriend(fid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _drop_friendship(db, membership(db, user, fid))
    db.commit()


@router.post("/blocks", status_code=201)
def block(data: BlockIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if data.user_id == user.id or not db.get(User, data.user_id):
        raise HTTPException(404, "User not found")
    if not db.scalar(select(Block.id).where(Block.blocker_id == user.id, Block.blocked_id == data.user_id)):
        db.add(Block(blocker_id=user.id, blocked_id=data.user_id))
    f = friendship_between(db, user.id, data.user_id)
    if f:
        _drop_friendship(db, f)
    db.execute(delete(FriendRequest).where(or_(
        (FriendRequest.from_id == user.id) & (FriendRequest.to_id == data.user_id),
        (FriendRequest.from_id == data.user_id) & (FriendRequest.to_id == user.id))))
    db.execute(delete(Follow).where(or_(
        (Follow.follower_id == user.id) & (Follow.followed_id == data.user_id),
        (Follow.follower_id == data.user_id) & (Follow.followed_id == user.id))))
    db.commit()
    return {"ok": True}


@router.delete("/blocks", status_code=204)
def clear_blocks(user: User = Depends(current_user), db: Session = Depends(get_db)):
    db.execute(delete(Block).where(Block.blocker_id == user.id))
    db.commit()


@router.post("/reports", status_code=201)
def report(data: ReportIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    target_model = {"post": Post, "user": User, "message": Message}[data.kind]
    if not db.get(target_model, data.target_id):
        raise HTTPException(404, "Report target not found")
    if data.kind == "user" and data.target_id == user.id:
        raise HTTPException(400, "You cannot report your own account.")
    if db.scalar(select(Report.id).where(Report.reporter_id == user.id, Report.kind == data.kind,
                                        Report.target_id == data.target_id, Report.status == "open")):
        return {"ok": True}
    db.add(Report(reporter_id=user.id, kind=data.kind, target_id=data.target_id))
    db.commit()
    return {"ok": True}
