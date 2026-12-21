"""Run only against a disposable local PK DB; exercises real browser/social workflows."""
import os
from uuid import uuid4
from playwright.sync_api import expect, sync_playwright

URL = os.environ.get("PK_SMOKE_URL", "http://127.0.0.1:4277")
assert URL.startswith(("http://127.0.0.1:", "http://localhost:")), "Local test only"
uid=uuid4().hex[:8]
alice_username=f"alice_{uid}"
bob_username=f"bob_{uid}"
alice_email=f"{alice_username}@example.test"
password="FictionalTestPass123"

def tab(page, name):
    page.locator(f'.nav button[data-t="{name}"]').click()

def sub(page, name):
    page.locator(f'.seg button[data-s="{name}"]').click()

def no_overflow(page):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")

with sync_playwright() as p:
    browser=p.chromium.launch(executable_path=os.getenv("PK_CHROMIUM_PATH"),args=["--no-sandbox","--disable-dev-shm-usage","--single-process","--no-zygote"])
    page=browser.new_page(viewport={"width":1440,"height":900},service_workers="block",accept_downloads=True)
    errors=[]
    page.on("pageerror",lambda err: errors.append(str(err)))
    page.goto(URL)
    assert page.request.get(URL+"/api/health").json()["ok"]
    bob=page.request.post(URL+"/api/auth/register",data={"name":'Demo "Bob"', "username":bob_username,
                           "email":f"{bob_username}@example.test","password":password})
    assert bob.status==201,bob.text()
    hb={"Authorization":"Bearer "+bob.json()["token"]}
    page.get_by_role("button",name="New here? Create an account").click()
    page.locator("#a-name").fill("Demo Alice")
    page.locator("#a-username").fill(alice_username)
    page.locator("#a-email").fill(alice_email)
    page.locator("#a-pass").fill(password)
    page.locator("#a-pass").press("Enter")
    page.get_by_role("button",name="I saved it, continue").click()
    expect(page.locator("#page-title")).to_have_text("Your promises")
    ha={"Authorization":"Bearer "+page.evaluate("localStorage.getItem('pk-token')")}

    page.get_by_role("button",name="+ New promise").click()
    page.locator("#f-text").fill("Send the demo report")
    page.locator("#f-person").fill("Demo Bob")
    page.get_by_role("button",name="Save promise").click()
    expect(page.get_by_text("Send the demo report",exact=True)).to_be_visible()

    tab(page,"chats")
    sub(page,"friends")
    page.locator("#fq").fill(bob_username)
    page.locator("#fq").press("Enter")
    expect(page.get_by_text('Demo "Bob"',exact=True)).to_be_visible()
    page.get_by_role("button",name="Send friend request").click()
    expect(page.get_by_text("Friend request sent.")).to_be_visible()
    rid=page.request.get(URL+"/api/friends/requests",headers=hb).json()["incoming"][0]["id"]
    accepted=page.request.post(URL+f"/api/friends/requests/{rid}/accept",headers=hb)
    assert accepted.ok,accepted.text()
    fid=accepted.json()["friendship_id"]

    post=page.request.post(URL+"/api/posts",headers=hb,data={"kind":"post","text":"A friend posted a demo update."}).json()
    story=page.request.post(URL+"/api/posts",headers=hb,data={"kind":"story","text":"A friend posted a demo story.","bg":"violet"}).json()
    tab(page,"feed")
    expect(page.get_by_text(post["text"],exact=True)).to_be_visible()
    expect(page.locator("#bgrow")).to_be_hidden()
    page.locator(f'button[data-act="like"][data-id="{post["id"]}"]').click()
    expect(page.locator(f'button[data-act="like"][data-id="{post["id"]}"]')).to_have_text("♥ 1")
    page.get_by_role("button",name='View Demo "Bob"\'s story').click()
    expect(page.get_by_role("dialog",name='Story by Demo "Bob"')).to_be_visible()
    expect(page.get_by_text(story["text"],exact=True)).to_be_visible()
    page.get_by_role("button",name="Close story").click()
    expect(page.get_by_role("dialog",name='Story by Demo "Bob"')).to_have_count(0)
    viewers=page.request.get(URL+f"/api/posts/{story['id']}/viewers",headers=hb).json()
    assert [u["username"] for u in viewers]==[alice_username]
    page.locator("#pt").fill("Alice demo post")
    page.locator("#pk").select_option("post")
    page.get_by_role("button",name="Share",exact=True).click()
    expect(page.get_by_text("Alice demo post",exact=True)).to_be_visible()
    page.get_by_role("button",name="Add a story").click()
    expect(page.locator("#bgrow")).to_be_visible()
    page.get_by_role("button",name="coral background").click()
    page.locator("#pt").fill("Alice demo story")
    page.get_by_role("button",name="Share",exact=True).click()
    expect(page.get_by_role("button",name="View Demo Alice's story")).to_be_visible()
    page.get_by_role("button",name="View Demo Alice's story").click()
    expect(page.get_by_text("Alice demo story",exact=True)).to_be_visible()
    page.get_by_role("button",name="Close story").click()
    page.set_viewport_size({"width":390,"height":844})
    no_overflow(page)
    page.set_viewport_size({"width":1440,"height":900})

    tab(page,"chats")
    sub(page,"chats")
    page.get_by_role("button",name='Open chat with Demo "Bob"').click()
    expect(page.get_by_role("log",name='Conversation with Demo "Bob"')).to_be_visible()
    page.locator("#ci").fill("Alice demo message")
    # Simultaneous clicks must only create one message.
    page.get_by_role("button",name="Send message").evaluate("(b)=>{b.click();b.click()}")
    expect(page.get_by_text("Alice demo message",exact=True)).to_have_count(1)
    assert [m["text"] for m in page.request.get(URL+f"/api/chats/{fid}/messages",headers=hb).json()]==["Alice demo message"]
    page.request.post(URL+f"/api/chats/{fid}/messages",headers=hb,data={"text":"Bob demo reply"})
    expect(page.get_by_text("Bob demo reply",exact=True)).to_be_visible()
    page.locator("#ci").fill("Sent with Enter")
    page.locator("#ci").press("Enter")
    expect(page.get_by_text("Sent with Enter",exact=True)).to_be_visible()
    assert page.locator("#msgs .bub").all_text_contents() == ["Alice demo message","Bob demo reply","Sent with Enter"]
    page.locator("#chat-file").set_input_files({"name":"demo.txt","mimeType":"text/plain","buffer":b"fictional file"})
    expect(page.get_by_role("button",name="Download file: demo.txt")).to_be_visible()
    page.get_by_role("button",name="Download file: demo.txt").click()
    expect(page.get_by_role("link",name="Download demo.txt")).to_be_visible()
    page.set_viewport_size({"width":390,"height":844})
    no_overflow(page)

    sub(page,"shared")
    expect(page.locator("#st")).to_be_visible()
    page.locator("#st").fill("Demonstrate shared promise")
    page.get_by_role("button",name="Make promise").click()
    expect(page.get_by_text("Demonstrate shared promise",exact=True)).to_be_visible()
    sp=next(x for x in page.request.get(URL+"/api/shared",headers=hb).json() if x["text"]=="Demonstrate shared promise")
    assert page.request.post(URL+f"/api/shared/{sp['id']}/accept",headers=hb).ok
    sub(page,"friends")
    sub(page,"shared")
    page.get_by_role("button",name="Submit as completed").click()
    expect(page.get_by_text("Awaiting confirmation",exact=False)).to_be_visible()
    assert page.request.post(URL+f"/api/shared/{sp['id']}/close",headers=hb,data={"status":"kept"}).ok
    sub(page,"groups")
    page.locator("#group-name").fill("Demo group")
    page.get_by_role("button",name="Create",exact=True).click()
    expect(page.get_by_role("button",name="Demo group · 1 members")).to_be_visible()
    sub(page,"shared")
    expect(page.get_by_text("Confirmed kept",exact=False)).to_be_visible()
    no_overflow(page)

    tab(page,"me")
    page.get_by_role("button",name="Log out").click()
    page.get_by_role("button",name="Tap again to log out").click()
    expect(page.get_by_role("heading",name="Welcome back")).to_be_visible()
    page.locator("#a-email").fill(alice_email)
    page.locator("#a-pass").fill(password)
    page.locator("#a-pass").press("Enter")
    expect(page.locator("#page-title")).to_have_text("Your promises")
    expect(page.get_by_text("Send the demo report",exact=True)).to_be_visible()
    assert not errors,errors
    print("Passed: actual registration/login, friend request, populated feed, story views, likes, post/story creation, private promise, live chat reply, deduplicated sends, attachment, group and shared promise confirmation; mobile/desktop.")
    browser.close()
