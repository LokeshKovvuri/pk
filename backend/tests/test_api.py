from datetime import date, timedelta

from .conftest import register


def test_auth_flow(client):
    h, d = register(client, "alice")
    assert d["recovery_key"] and len(d["recovery_key"]) == 19
    assert client.post("/api/auth/register", json={"name": "A", "username": "alice", "email": "x@y.com", "password": "password123"}).status_code == 409
    assert client.post("/api/auth/login", json={"email": "alice@example.com", "password": "wrong-pass"}).status_code == 401
    ok = client.post("/api/auth/login", json={"email": "ALICE@example.com", "password": "password123"})
    assert ok.status_code == 200
    assert client.get("/api/me").status_code == 401
    assert client.get("/api/me", headers=h).json()["username"] == "alice"
    # recovery key resets the password and rotates the key
    r = client.post("/api/auth/reset", json={"email": "alice@example.com", "recovery_key": d["recovery_key"].lower(), "new_password": "newpassword9"})
    assert r.status_code == 200 and r.json()["recovery_key"] != d["recovery_key"]
    assert client.post("/api/auth/login", json={"email": "alice@example.com", "password": "newpassword9"}).status_code == 200
    assert client.post("/api/auth/reset", json={"email": "alice@example.com", "recovery_key": d["recovery_key"], "new_password": "anotherpass1"}).status_code == 400


def test_promises_stats_and_repeat(client):
    h, _ = register(client, "bob")
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    p = client.post("/api/promises", headers=h, json={"direction": "mine", "text": "Call Mom", "person": "Mom", "due": yesterday, "repeat": "weekly"}).json()
    client.post("/api/promises", headers=h, json={"direction": "theirs", "text": "Send photos", "person": "Sam"})
    assert len(client.get("/api/promises", headers=h).json()) == 2
    closed = client.post(f"/api/promises/{p['id']}/close", headers=h, json={"status": "kept"}).json()
    assert closed["status"] == "kept" and closed["late"] is True
    open_ = client.get("/api/promises", headers=h).json()
    assert len(open_) == 2 and any(x["text"] == "Call Mom" and x["due"] >= date.today().isoformat() for x in open_)  # next occurrence spawned
    s = client.get("/api/stats", headers=h).json()
    assert s["kept_pct"] == 100 and s["streak"] == 1 and s["on_time_pct"] == 0
    assert client.get("/api/promises?status=closed&q=mom", headers=h).json()[0]["id"] == p["id"]
    assert client.post(f"/api/promises/{p['id']}/close", headers=h, json={"status": "kept"}).status_code == 409
    client.post(f"/api/promises/{p['id']}/reopen", headers=h)
    assert client.delete(f"/api/promises/{p['id']}", headers=h).status_code == 204


def test_promises_are_private(client):
    h1, _ = register(client, "carol")
    h2, _ = register(client, "dave")
    p = client.post("/api/promises", headers=h1, json={"direction": "mine", "text": "Secret", "person": "X"}).json()
    assert client.patch(f"/api/promises/{p['id']}", headers=h2, json={"text": "hacked"}).status_code == 404
    assert client.delete(f"/api/promises/{p['id']}", headers=h2).status_code == 404
    assert client.get("/api/promises", headers=h2).json() == []


def _befriend(client, ha, hb, b_username):
    assert client.post("/api/friends/requests", headers=ha, json={"username": b_username}).status_code == 201
    rid = client.get("/api/friends/requests", headers=hb).json()["incoming"][0]["id"]
    return client.post(f"/api/friends/requests/{rid}/accept", headers=hb).json()["friendship_id"]


def test_friends_chat_feed_shared(client):
    ha, _ = register(client, "erin")
    hb, _ = register(client, "frank")
    hc, _ = register(client, "gina")
    assert client.get("/api/users/search?username=frank", headers=ha).json()["name"] == "Frank"
    fid = _befriend(client, ha, hb, "frank")
    assert [f["user"]["username"] for f in client.get("/api/friends", headers=ha).json()] == ["frank"]

    # chat: live delivery over WebSocket + access control
    tok = hb["Authorization"].split()[1]
    with client.websocket_connect(f"/ws?token={tok}") as ws:
        sent = client.post(f"/api/chats/{fid}/messages", headers=ha, json={"text": "hello"})
        assert sent.status_code == 201
        assert ws.receive_json()["message"]["text"] == "hello"
    assert [m["text"] for m in client.get(f"/api/chats/{fid}/messages", headers=hb).json()] == ["hello"]
    assert client.get(f"/api/chats/{fid}/messages", headers=hc).status_code == 404
    assert client.post(f"/api/chats/{fid}/messages", headers=hc, json={"text": "intrude"}).status_code == 404
    try:
        with client.websocket_connect("/ws?token=bad"):
            raise AssertionError("bad token must be rejected")
    except Exception as e:
        assert "AssertionError" not in type(e).__name__

    # feed visibility: friends see posts, strangers do not; stories; likes
    post = client.post("/api/posts", headers=ha, json={"kind": "post", "text": "Kept it!"}).json()
    client.post("/api/posts", headers=ha, json={"kind": "story", "text": "story"})
    fb = client.get("/api/feed", headers=hb).json()
    assert [p["text"] for p in fb["posts"]] == ["Kept it!"] and len(fb["stories"]) == 1
    assert client.get("/api/feed", headers=hc).json() == {"stories": [], "posts": []}
    assert client.post(f"/api/posts/{post['id']}/like", headers=hb).json() == {"liked": True, "likes": 1}
    assert client.post(f"/api/posts/{post['id']}/like", headers=hc).status_code == 404
    assert client.post(f"/api/posts/{post['id']}/like", headers=hb).json() == {"liked": False, "likes": 0}

    # shared promises require acceptance, completion submission, and recipient confirmation
    sp = client.post("/api/shared", headers=ha, json={"friendship_id": fid, "text": "Bring the book"}).json()
    assert sp["status"] == "pending"
    assert client.post(f"/api/shared/{sp['id']}/complete", headers=ha).status_code == 409
    assert client.post(f"/api/shared/{sp['id']}/accept", headers=ha).status_code == 404
    assert client.post(f"/api/shared/{sp['id']}/accept", headers=hb).json()["status"] == "accepted"
    assert client.post(f"/api/shared/{sp['id']}/complete", headers=ha).json()["status"] == "awaiting_confirmation"
    assert client.post(f"/api/shared/{sp['id']}/close", headers=ha, json={"status": "kept"}).status_code == 404
    done = client.post(f"/api/shared/{sp['id']}/close", headers=hb, json={"status": "kept"}).json()
    assert done["status"] == "kept"
    assert client.post("/api/shared", headers=hc, json={"friendship_id": fid, "text": "x"}).status_code == 404

    # block removes the friendship and hides both people from each other
    uid_b = client.get("/api/me", headers=hb).json()["id"]
    assert client.post("/api/blocks", headers=ha, json={"user_id": uid_b}).status_code == 201
    assert client.get("/api/friends", headers=ha).json() == []
    assert client.get("/api/users/search?username=frank", headers=ha).status_code == 404
    assert client.get("/api/users/search?username=erin", headers=hb).status_code == 404


def test_stories_views_and_status(client):
    from datetime import timedelta
    from app.db import SessionLocal
    from app.models import User, utcnow

    ha, _ = register(client, "hana")
    hb, _ = register(client, "ivan")
    hc, _ = register(client, "jade")
    fid = _befriend(client, ha, hb, "ivan")

    # story with a background color; the viewer is recorded once and only the author sees who viewed
    story = client.post("/api/posts", headers=ha, json={"kind": "story", "text": "Big news", "bg": "violet"}).json()
    assert story["bg"] == "violet" and story["views"] == 0
    assert client.post("/api/posts", headers=ha, json={"kind": "story", "text": "x", "bg": "neon"}).status_code == 422
    assert client.post("/api/posts", headers=ha, json={"kind": "post", "text": "plain", "bg": "teal"}).json()["bg"] == ""
    assert client.post(f"/api/posts/{story['id']}/view", headers=hb).status_code == 204
    assert client.post(f"/api/posts/{story['id']}/view", headers=hb).status_code == 204  # idempotent
    assert client.post(f"/api/posts/{story['id']}/view", headers=hc).status_code == 404  # strangers cannot
    mine = client.get("/api/feed", headers=ha).json()["stories"][0]
    assert mine["views"] == 1 and mine["viewed"] is True
    theirs = client.get("/api/feed", headers=hb).json()["stories"][0]
    assert theirs["viewed"] is True and theirs["views"] == 0
    assert [u["username"] for u in client.get(f"/api/posts/{story['id']}/viewers", headers=ha).json()] == ["ivan"]
    assert client.get(f"/api/posts/{story['id']}/viewers", headers=hb).status_code == 404

    # status with an expiry: friends see it until it runs out
    me = client.patch("/api/me", headers=ha, json={"status": "At work", "status_hours": 4}).json()
    assert me["status"] == "At work" and me["status_until"]
    assert client.get("/api/friends", headers=hb).json()[0]["user"]["status"] == "At work"
    with SessionLocal() as db:
        u = db.query(User).filter(User.username == "hana").one()
        u.status_until = utcnow() - timedelta(minutes=1)
        db.commit()
    assert client.get("/api/friends", headers=hb).json()[0]["user"]["status"] == ""
    assert client.get("/api/me", headers=ha).json()["status"] == ""
    forever = client.patch("/api/me", headers=ha, json={"status": "Busy", "status_hours": 0}).json()
    assert forever["status"] == "Busy" and forever["status_until"] is None
    assert client.patch("/api/me", headers=ha, json={"status": ""}).json()["status"] == ""


def test_private_groups_and_group_promises(client):
    ha, _ = register(client, "groupowner")
    hb, _ = register(client, "groupfriend")
    hc, _ = register(client, "groupstranger")
    fid = _befriend(client, ha, hb, "groupfriend")
    owner_id = client.get("/api/me", headers=ha).json()["id"]
    friend_id = client.get("/api/me", headers=hb).json()["id"]

    group = client.post("/api/groups", headers=ha, json={"name": "Small circle"}).json()
    assert group["member_count"] == 1
    assert client.post(f"/api/groups/{group['id']}/members", headers=ha, json={"user_id": friend_id}).status_code == 201
    invite = client.get("/api/groups/invitations", headers=hb).json()[0]
    assert invite["group"]["id"] == group["id"]
    assert client.get("/api/groups", headers=hb).json() == []
    assert client.post(f"/api/groups/invitations/{invite['id']}/accept", headers=hb).status_code == 204
    assert client.get(f"/api/groups/{group['id']}", headers=hb).json()["member_count"] == 2

    promise = client.post("/api/promises", headers=ha, json={
        "direction": "mine", "text": "Finish the draft", "person": "Friend",
        "category": "Work", "priority": "high", "group_id": group["id"],
        "remind_at": "2026-12-09T10:00:00+05:30",
    })
    assert promise.status_code == 201, promise.text
    data = promise.json()
    assert data["category"] == "Work" and data["priority"] == "high" and data["group_id"] == group["id"]
    assert data["remind_at"] == "2026-12-09T04:30:00Z"
    assert data["id"] in [p["id"] for p in client.get("/api/promises", headers=hb).json()]
    assert client.get("/api/promises", headers=hc).json() == []
    assert client.patch(f"/api/promises/{data['id']}", headers=hb, json={"text": "changed"}).status_code == 404
    assert client.delete(f"/api/friends/{fid}", headers=ha).status_code == 204
    assert data["id"] not in [p["id"] for p in client.get("/api/promises", headers=hb).json()]
    assert owner_id != friend_id and fid > 0


def test_completion_proof_and_exports(client):
    h, _ = register(client, "proofowner")
    other, _ = register(client, "proofother")
    p = client.post("/api/promises", headers=h, json={
        "direction": "mine", "text": "Send the report", "person": "Sam",
        "due": "2026-12-14", "category": "Work", "priority": "high",
    }).json()
    assert client.post(f"/api/promises/{p['id']}/attachments", headers={**h, "Content-Type": "image/png"},
                       content=b"\x89PNG\r\n\x1a\nproof").status_code == 409
    client.post(f"/api/promises/{p['id']}/close", headers=h, json={"status": "kept"})
    upload = client.post(f"/api/promises/{p['id']}/attachments",
                         headers={**h, "Content-Type": "image/png", "X-File-Name": "done%20proof.png"},
                         content=b"\x89PNG\r\n\x1a\nproof")
    assert upload.status_code == 201, upload.text
    attachment = upload.json()
    assert attachment["filename"] == "done proof.png"
    assert client.get(f"/api/promises/{p['id']}/attachments", headers=other).status_code == 404
    downloaded = client.get(f"/api/promises/{p['id']}/attachments/{attachment['id']}", headers=h)
    assert downloaded.status_code == 200 and downloaded.content.endswith(b"proof")
    assert downloaded.headers["x-content-type-options"] == "nosniff"
    invalid = client.post(f"/api/promises/{p['id']}/attachments",
                          headers={**h, "Content-Type": "image/png"}, content=b"not a png")
    assert invalid.status_code == 415
    client.post("/api/promises", headers=h, json={
        "direction": "mine", "text": "Calendar entry", "person": "Sam", "due": "2026-12-14",
    })

    csv_export = client.get("/api/promises/export.csv", headers=h)
    assert "priority,category" in csv_export.text and "Send the report" in csv_export.text
    calendar = client.get("/api/promises/export.ics", headers=h)
    assert calendar.status_code == 200 and "SUMMARY:Calendar entry" in calendar.text


def test_email_password_reset_is_single_use(client, monkeypatch):
    from app.config import get_settings
    from app.routers import auth

    h, _ = register(client, "mailreset")
    settings = get_settings()
    monkeypatch.setattr(settings, "smtp_host", "mail.example.test")
    monkeypatch.setattr(settings, "smtp_port", 587)
    monkeypatch.setattr(settings, "smtp_user", "user")
    monkeypatch.setattr(settings, "smtp_password", "password")
    monkeypatch.setattr(settings, "smtp_from", "Promise Keeper <noreply@example.test>")
    monkeypatch.setattr(settings, "frontend_url", "https://app.example.test")
    messages = []

    class FakeSMTP:
        def __init__(self, *args, **kwargs): pass
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def starttls(self): pass
        def login(self, *args): pass
        def send_message(self, message): messages.append(message)

    monkeypatch.setattr(auth.smtplib, "SMTP", FakeSMTP)
    sent = client.post("/api/auth/password-reset/request", json={"email": "MAILRESET@example.com"})
    assert sent.status_code == 202 and len(messages) == 1
    import re
    token = re.search(r"#reset=([^\s]+)", messages[0].get_content()).group(1)
    reset = client.post("/api/auth/password-reset/confirm", json={"token": token, "new_password": "updated-pass-123"})
    assert reset.status_code == 204
    assert client.post("/api/auth/login", json={"email": "mailreset@example.com", "password": "updated-pass-123"}).status_code == 200
    assert client.post("/api/auth/password-reset/confirm", json={"token": token, "new_password": "another-pass-123"}).status_code == 400


def test_push_subscription_and_admin_moderation(client, monkeypatch):
    from app.config import get_settings

    admin_headers, _ = register(client, "moderator")
    author_headers, _ = register(client, "reportauthor")
    reporter_headers, _ = register(client, "reporter")
    post = client.post("/api/posts", headers=author_headers, json={"text": "Reported post"}).json()
    report = client.post("/api/reports", headers=reporter_headers,
                         json={"kind": "post", "target_id": post["id"]})
    assert report.status_code == 201
    settings = get_settings()
    monkeypatch.setattr(settings, "admin_emails", {"moderator@example.com"})
    assert client.get("/api/me", headers=admin_headers).json()["is_admin"] is True
    assert client.get("/api/admin/reports", headers=reporter_headers).status_code == 403
    reports = client.get("/api/admin/reports", headers=admin_headers).json()
    assert len(reports) == 1 and reports[0]["target_id"] == post["id"]
    assert client.post(f"/api/admin/reports/{reports[0]['id']}/resolve", headers=admin_headers,
                       json={"action": "remove"}).status_code == 204
    assert client.get("/api/feed", headers=author_headers).json()["posts"] == []
    suspended_headers, _ = register(client, "suspendeduser")
    suspended_id = client.get("/api/me", headers=suspended_headers).json()["id"]
    assert client.post("/api/reports", headers=reporter_headers,
                       json={"kind": "user", "target_id": suspended_id}).status_code == 201
    report = client.get("/api/admin/reports", headers=admin_headers).json()[0]
    assert client.post(f"/api/admin/reports/{report['id']}/resolve", headers=admin_headers,
                       json={"action": "remove"}).status_code == 204
    assert client.get("/api/me", headers=suspended_headers).status_code == 403

    endpoint = "https://push.example.test/device/1"
    assert client.post("/api/push/subscriptions", headers=author_headers, json={
        "endpoint": endpoint, "keys": {"p256dh": "p" * 24, "auth": "a" * 12}
    }).status_code == 201
    assert client.delete("/api/push/subscriptions", headers=author_headers, params={"endpoint": endpoint}).status_code == 204


def test_due_push_dispatch_sends_once(client, monkeypatch):
    from datetime import datetime, timezone
    import sys
    from types import SimpleNamespace
    from app.config import get_settings
    from app.db import SessionLocal
    from app.models import Promise

    h, _ = register(client, "pushrecipient")
    settings = get_settings()
    monkeypatch.setattr(settings, "vapid_public_key", "public")
    monkeypatch.setattr(settings, "vapid_private_key", "private")
    monkeypatch.setattr(settings, "vapid_claim_email", "mailto:admin@example.test")
    sent = []
    class FakePushError(Exception): pass
    monkeypatch.setitem(sys.modules, "pywebpush", SimpleNamespace(
        WebPushException=FakePushError,
        webpush=lambda **kwargs: sent.append(kwargs),
    ))
    endpoint = "https://push.example.test/device/pushrecipient"
    assert client.post("/api/push/subscriptions", headers=h, json={
        "endpoint": endpoint, "keys": {"p256dh": "p" * 24, "auth": "a" * 12}
    }).status_code == 201
    promise = client.post("/api/promises", headers=h, json={
        "direction": "mine", "text": "Push me", "person": "Sam",
        "remind_at": (datetime.now(timezone.utc) - timedelta(days=1)).isoformat(),
    }).json()
    response = client.post("/api/notifications/dispatch-due", headers=h)
    assert response.status_code == 200 and response.json() == {"sent": 1}
    assert sent[0]["subscription_info"]["endpoint"] == endpoint
    with SessionLocal() as db:
        row = db.get(Promise, promise["id"])
        first_date = row.last_reminded_on
    assert client.post("/api/notifications/dispatch-due", headers=h).json() == {"sent": 0}
    with SessionLocal() as db:
        assert db.get(Promise, promise["id"]).last_reminded_on == first_date


def test_websocket_call_signaling_requires_friendship(client):
    ha, _ = register(client, "caller")
    hb, _ = register(client, "callee")
    _, _ = register(client, "outsider")
    fid = _befriend(client, ha, hb, "callee")
    token_a = ha["Authorization"].split()[1]
    token_b = hb["Authorization"].split()[1]
    with client.websocket_connect(f"/ws?token={token_a}") as caller, \
         client.websocket_connect(f"/ws?token={token_b}") as callee:
        caller.send_json({"type": "call_invite", "friendship_id": fid, "mode": "video"})
        invite = callee.receive_json()
        assert invite == {"type": "call_invite", "friendship_id": fid, "from_id": client.get("/api/me", headers=ha).json()["id"], "mode": "video"}
        callee.send_json({"type": "call_accept", "friendship_id": fid, "mode": "video"})
        assert caller.receive_json()["type"] == "call_accept"
        caller.send_json({"type": "call_signal", "friendship_id": fid, "signal": {"type": "offer", "sdp": "offer"}})
        assert callee.receive_json()["signal"]["sdp"] == "offer"


def test_call_invite_reports_offline_friend(client):
    ha, _ = register(client, "caller_offline")
    hb, _ = register(client, "callee_offline")
    fid = _befriend(client, ha, hb, "callee_offline")
    token = ha["Authorization"].split()[1]
    with client.websocket_connect(f"/ws?token={token}") as caller:
        caller.send_json({"type": "call_invite", "friendship_id": fid, "mode": "audio"})
        error = caller.receive_json()
        assert error["type"] == "call_error"
        assert error["friendship_id"] == fid
        assert "offline" in error["message"]


def test_call_config_always_allows_stun_only_calls(client, monkeypatch):
    from types import SimpleNamespace

    from app.routers import features

    h, _ = register(client, "callconfig")
    settings = SimpleNamespace(turn_urls=[], turn_username="", turn_credential="")
    monkeypatch.setattr(features, "get_settings", lambda: settings)
    response = client.get("/api/calls/config", headers=h)
    assert response.status_code == 200
    assert response.json() == {"ice_servers": [{"urls": "stun:stun.l.google.com:19302"}], "warning": ""}

    settings.turn_urls = ["turn:relay.example.test:3478"]
    response = client.get("/api/calls/config", headers=h)
    assert response.status_code == 200
    assert response.json()["ice_servers"] == [{"urls": "stun:stun.l.google.com:19302"}]
    assert "STUN only" in response.json()["warning"]

    settings.turn_username = "user"
    settings.turn_credential = "secret"
    response = client.get("/api/calls/config", headers=h)
    assert response.status_code == 200
    assert response.json()["ice_servers"] == [
        {"urls": "stun:stun.l.google.com:19302"},
        {"urls": ["turn:relay.example.test:3478"], "username": "user", "credential": "secret"},
    ]


def test_follows_are_independent_and_blocked_users_cannot_follow_or_view(client):
    follower_headers, _ = register(client, "follower")
    followed_headers, _ = register(client, "followed")
    follower_id = client.get("/api/me", headers=follower_headers).json()["id"]
    followed_id = client.get("/api/me", headers=followed_headers).json()["id"]
    friendship_id = _befriend(client, follower_headers, followed_headers, "followed")

    followed = client.post(f"/api/users/{followed_id}/follow", headers=follower_headers)
    assert followed.status_code == 201 and followed.json() == {"following": True}
    profile = client.get("/api/users/search", headers=follower_headers, params={"username": "followed"}).json()
    assert profile["is_following"] is True and profile["follower_count"] == 1
    assert client.get(f"/api/users/{followed_id}/followers", headers=follower_headers).json()[0]["id"] == follower_id
    assert client.get("/api/friends", headers=follower_headers).json()[0]["friendship_id"] == friendship_id

    assert client.delete(f"/api/friends/{friendship_id}", headers=follower_headers).status_code == 204
    assert client.get("/api/users/search", headers=follower_headers, params={"username": "followed"}).json()["is_following"]

    assert client.post("/api/blocks", headers=follower_headers, json={"user_id": followed_id}).status_code == 201
    assert client.get(f"/api/users/{followed_id}/followers", headers=follower_headers).status_code == 404
    assert client.post(f"/api/users/{followed_id}/follow", headers=follower_headers).status_code == 404
    assert client.get("/api/users/search", headers=followed_headers, params={"username": "follower"}).status_code == 404
    assert client.get(f"/api/users/{followed_id}/followers").status_code == 401


def test_chat_attachments_and_one_time_locations_are_private_and_limited(client):
    alice_headers, _ = register(client, "chatmediaalice")
    bob_headers, _ = register(client, "chatmediabob")
    outsider_headers, _ = register(client, "chatmediaoutsider")
    friendship_id = _befriend(client, alice_headers, bob_headers, "chatmediabob")
    photo = b"\xff\xd8\xff" + b"photo"

    uploaded = client.post(
        f"/api/chats/{friendship_id}/attachments",
        headers={**alice_headers, "Content-Type": "image/jpeg", "X-File-Name": "holiday.jpg"},
        content=photo,
    )
    assert uploaded.status_code == 201, uploaded.text
    attachment_message = uploaded.json()
    assert attachment_message["kind"] == "attachment"
    assert attachment_message["attachment"]["filename"] == "holiday.jpg"

    downloaded = client.get(
        f"/api/chats/{friendship_id}/attachments/{attachment_message['attachment']['id']}",
        headers=bob_headers,
    )
    assert downloaded.status_code == 200 and downloaded.content == photo
    assert downloaded.headers["cache-control"] == "private, no-store"
    assert client.get(
        f"/api/chats/{friendship_id}/attachments/{attachment_message['attachment']['id']}",
        headers=outsider_headers,
    ).status_code == 404
    assert client.post(
        f"/api/chats/{friendship_id}/attachments",
        headers={**alice_headers, "Content-Type": "image/png"},
        content=photo,
    ).status_code == 415
    assert client.post(
        f"/api/chats/{friendship_id}/attachments",
        headers={**alice_headers, "Content-Type": "image/jpeg"},
        content=b"x" * (10 * 1024 * 1024 + 1),
    ).status_code == 413

    shared = client.post(
        f"/api/chats/{friendship_id}/location",
        headers=alice_headers,
        json={"latitude": 47.6062, "longitude": -122.3321},
    )
    assert shared.status_code == 201
    assert shared.json()["kind"] == "location"
    assert shared.json()["latitude"] == 47.6062
    assert shared.json()["longitude"] == -122.3321
    assert client.get(f"/api/chats/{friendship_id}/messages", headers=bob_headers).json()[-1]["kind"] == "location"
    assert client.post(
        f"/api/chats/{friendship_id}/location",
        headers=outsider_headers,
        json={"latitude": 47, "longitude": -122},
    ).status_code == 404
    assert client.post(
        f"/api/chats/{friendship_id}/location",
        headers=alice_headers,
        json={"latitude": 91, "longitude": 0},
    ).status_code == 422
    assert client.post(
        f"/api/chats/{friendship_id}/location",
        headers={**alice_headers, "Content-Type": "application/json"},
        content='{"latitude":NaN,"longitude":0}',
    ).status_code == 422
    assert client.post("/api/blocks", headers=bob_headers, json={
        "user_id": client.get("/api/me", headers=alice_headers).json()["id"],
    }).status_code == 201
    assert client.get(
        f"/api/chats/{friendship_id}/attachments/{attachment_message['attachment']['id']}",
        headers=alice_headers,
    ).status_code == 404


def test_profile_fields_and_avatar_validation_and_block_access(client):
    alice_headers, _ = register(client, "profilealice")
    bob_headers, _ = register(client, "profilebob")
    updated = client.patch("/api/me", headers=alice_headers, json={"bio": "  Here to keep promises.  "})
    assert updated.status_code == 200 and updated.json()["bio"] == "Here to keep promises."
    assert client.patch("/api/me", headers=alice_headers, json={"bio": "x" * 281}).status_code == 422

    photo = b"\x89PNG\r\n\x1a\n" + b"image"
    avatar = client.put(
        "/api/me/avatar",
        headers={**alice_headers, "Content-Type": "image/png"},
        content=photo,
    )
    assert avatar.status_code == 200 and avatar.json()["avatar_url"] == f"/api/users/{avatar.json()['id']}/avatar"
    avatar_url = avatar.json()["avatar_url"]
    assert client.get(avatar_url, headers=bob_headers).content == photo
    assert client.put(
        "/api/me/avatar",
        headers={**alice_headers, "Content-Type": "image/png"},
        content=b"<script>alert(1)</script>",
    ).status_code == 415
    assert client.put(
        "/api/me/avatar",
        headers={**alice_headers, "Content-Type": "image/png"},
        content=b"x" * (5 * 1024 * 1024 + 1),
    ).status_code == 413
    assert client.get(avatar_url).status_code == 401

    alice_id = avatar.json()["id"]
    assert client.post("/api/blocks", headers=bob_headers, json={"user_id": alice_id}).status_code == 201
    assert client.get(avatar_url, headers=bob_headers).status_code == 404


def test_password_and_recovery_key_changes_revoke_old_tokens(client):
    headers, registered = register(client, "securityuser")
    changed = client.post("/api/auth/password/change", headers=headers, json={
        "current_password": "wrong-password", "new_password": "new-password-123",
    })
    assert changed.status_code == 400
    token = headers["Authorization"].split()[1]
    with client.websocket_connect(f"/ws?token={token}") as socket:
        changed = client.post("/api/auth/password/change", headers=headers, json={
            "current_password": "password123", "new_password": "new-password-123",
        })
        closed = socket.receive()
        assert closed["type"] == "websocket.close" and closed["code"] == 4401
    assert changed.status_code == 200 and changed.json()["recovery_key"] is None
    new_headers = {"Authorization": f"Bearer {changed.json()['token']}"}
    assert client.get("/api/me", headers=headers).status_code == 401
    assert client.get("/api/me", headers=new_headers).status_code == 200
    assert client.post("/api/auth/login", json={
        "email": "securityuser@example.com", "password": "password123",
    }).status_code == 401
    assert client.post("/api/auth/login", json={
        "email": "securityuser@example.com", "password": "new-password-123",
    }).status_code == 200

    rotated = client.post("/api/auth/recovery-key/rotate", headers=new_headers, json={
        "current_password": "new-password-123",
    })
    assert rotated.status_code == 200 and rotated.json()["recovery_key"]
    rotated_headers = {"Authorization": f"Bearer {rotated.json()['token']}"}
    assert client.get("/api/me", headers=new_headers).status_code == 401
    assert client.post("/api/auth/reset", json={
        "email": "securityuser@example.com",
        "recovery_key": registered["recovery_key"],
        "new_password": "should-not-work",
    }).status_code == 400
    reset = client.post("/api/auth/reset", json={
        "email": "securityuser@example.com",
        "recovery_key": rotated.json()["recovery_key"],
        "new_password": "recovered-password",
    })
    assert reset.status_code == 200
    assert client.get("/api/me", headers=rotated_headers).status_code == 401


def test_expired_stories_do_not_displace_posts_or_receive_views(client):
    from datetime import timedelta
    from app.db import SessionLocal
    from app.models import Post, utcnow

    ha, a = register(client, "freshfeedowner")
    hb, _ = register(client, "freshfeedfriend")
    _befriend(client, ha, hb, "freshfeedfriend")
    post = client.post("/api/posts", headers=ha, json={"kind": "post", "text": "Keep this post visible."}).json()
    active = client.post("/api/posts", headers=ha, json={"kind":"story", "text":"Current story"}).json()
    assert client.post("/api/posts", headers=ha, json={"kind":"post","text":"  "}).status_code == 422
    with SessionLocal() as db:
        expired_at = utcnow() - timedelta(seconds=1)
        # Populate more expired stories than the original combined query window.
        expired = [Post(author_id=a["user"]["id"],kind="story",text=f"Expired {i}",
                        expires_at=expired_at,created_at=utcnow()+timedelta(seconds=i+1)) for i in range(125)]
        db.add_all(expired)
        db.commit()
        old_id = expired[0].id
    feed = client.get("/api/feed",headers=hb).json()
    assert [p["id"] for p in feed["posts"]] == [post["id"]]
    assert [p["id"] for p in feed["stories"]] == [active["id"]]
    assert client.post(f"/api/posts/{old_id}/view",headers=hb).status_code == 404


def test_calendar_export_escapes_crlf_and_folds_utf8(client):
    h, _ = register(client, "calendarunicode")
    other, _ = register(client, "calendarprivate")
    title = "Review, deploy; " + "తెలుగు" * 12
    note = "Line one\rLine two\r\nLine three\nLiteral \\ path"
    created = client.post("/api/promises", headers=h, json={
        "direction": "mine", "text": title, "person": "Sam",
        "note": note, "due": "2026-12-26",
    })
    assert created.status_code == 201, created.text
    response = client.get("/api/promises/export.ics", headers=h)
    assert response.status_code == 200
    assert response.headers["content-disposition"].endswith('filename="promise-keeper.ics"')
    assert response.headers["cache-control"] == "private, no-store"
    raw_lines = response.content.split(b"\r\n")
    assert all(b"\r" not in line and b"\n" not in line for line in raw_lines)
    assert all(len(line) <= 75 for line in raw_lines)
    assert any(line.startswith(b" ") for line in raw_lines)
    unfolded = response.content.replace(b"\r\n ", b"").decode("utf-8")
    expected_title = title.replace(",", "\\,").replace(";", "\\;")
    assert f"SUMMARY:{expected_title}\r\n" in unfolded
    assert "DESCRIPTION:With Sam: Line one\\nLine two\\nLine three\\nLiteral \\\\ path\r\n" in unfolded
    assert unfolded.count("BEGIN:VEVENT\r\n") == 1
    assert "BEGIN:VEVENT" not in client.get("/api/promises/export.ics", headers=other).text
    assert client.get("/api/promises/export.ics").status_code == 401
