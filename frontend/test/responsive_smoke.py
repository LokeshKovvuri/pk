"""Run against an isolated local Promise Keeper server, never production.
Requires Python Playwright and a Chromium browser; use PK_CHROMIUM_PATH if needed.
"""
import os
from pathlib import Path
from uuid import uuid4
from playwright.sync_api import sync_playwright, expect

URL = os.environ.get("PK_SMOKE_URL", "http://127.0.0.1:4177")
assert URL.startswith(("http://127.0.0.1:", "http://localhost:")), "Local server only"
OUT = os.environ.get("PK_SCREENSHOTS")

def check(page, name, width):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), f"{name} overflows at {width}px"
    if OUT:
        Path(OUT).mkdir(parents=True, exist_ok=True)
        page.screenshot(path=f"{OUT}/{name}-{width}.png", full_page=True)

with sync_playwright() as p:
    args = ["--no-sandbox", "--disable-dev-shm-usage", "--single-process", "--no-zygote"]
    executable = os.environ.get("PK_CHROMIUM_PATH")
    browser = p.chromium.launch(executable_path=executable, args=args)
    page = browser.new_page(viewport={"width": 390, "height": 844}, service_workers="block")
    errors = []
    page.on("pageerror", lambda err: errors.append(str(err)))
    page.goto(URL)
    suffix = uuid4().hex[:8]
    email = f"pk-test-{suffix}@example.test"
    password = "LocalTestPass123"
    for width in (320, 390, 768, 1024, 1440):
        page.set_viewport_size({"width": width, "height": 844})
        expect(page.get_by_role("heading", name="Welcome back")).to_be_visible()
        check(page, "login", width)
        page.get_by_role("button", name="Show password").click()
        expect(page.locator("#a-pass")).to_have_attribute("type", "text")
        page.get_by_role("button", name="Hide password").click()
        page.get_by_role("button", name="New here? Create an account").click()
        check(page, "register", width)
        page.get_by_role("button", name="Back to log in").click()
    page.get_by_role("button", name="Email me a password reset link").click()
    page.locator("#a-email").fill(email)
    with page.expect_response(lambda res: "/api/auth/password-reset/request" in res.url):
        page.locator("#a-email").press("Enter")
    # SMTP is intentionally unavailable on this isolated test; see real server error, not JS failure.
    expect(page.locator("#a-err")).to_contain_text("not configured")
    page.get_by_role("button", name="Back to log in").click()
    page.get_by_role("button", name="New here? Create an account").click()
    page.locator("#a-name").fill("Preview Member")
    page.locator("#a-username").fill(f"preview_{suffix}")
    page.locator("#a-email").fill(email)
    page.locator("#a-pass").fill(password)
    page.locator("#a-pass").press("Enter")
    page.get_by_role("button", name="I saved it, continue").click()
    expect(page.locator("#page-title")).to_have_text("Your promises")
    expect(page.locator("#a-form")).to_have_count(0)
    page.get_by_role("button", name="+ New promise").click()
    # The discarded auth subtree must not intercept Enter in the signed-in UI.
    assert page.locator("#f-text").evaluate("(el) => el.dispatchEvent(new KeyboardEvent('keydown', {key:'Enter', bubbles:true, cancelable:true}))")
    page.locator("#f-text").fill("Share travel photos")
    page.locator("#f-person").fill("Alex")
    page.get_by_role("button", name="Save promise").click()
    expect(page.get_by_text("Share travel photos")).to_be_visible()
    for width in (320, 390, 768, 1024, 1440):
        page.set_viewport_size({"width": width, "height": 844})
        for tab, title in (("promises","Your promises"),("insights","Your insights"),("feed","Community feed"),("chats","Your connections"),("me","Your profile")):
            page.locator(f'.nav button[data-t="{tab}"]').click()
            expect(page.locator("#page-title")).to_have_text(title)
            page.wait_for_timeout(400)
            check(page, tab, width)
            expect(page.locator(f'.nav button[data-t="{tab}"]')).to_have_attribute("aria-current","page")
        page.locator(".nav button[data-t='chats']").click()
        for sub in ("groups", "shared", "friends"):
            page.locator(f'.seg button[data-s="{sub}"]').click()
            page.wait_for_timeout(300)
            check(page, sub, width)
        page.locator(".nav button[data-t='promises']").click()
        page.get_by_role("button", name="+ New promise").click()
        expect(page.locator("#dlg")).to_be_visible()
        check(page, "promise-dialog", width)
        page.get_by_role("button", name="Cancel", exact=True).click()
    assert not errors, errors
    print("Passed: actual registration, recovery-mail request handling, promise creation, auth and navigation at five viewport widths.")
    browser.close()
