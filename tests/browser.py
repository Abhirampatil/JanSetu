"""Exercise a fresh local server with temporary credentials and a disposable database."""

import json
import os
import secrets
import socket
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.request
import uuid
from contextlib import contextmanager
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.configure import generate  # noqa: E402


@contextmanager
def server(tls=False):
    with tempfile.TemporaryDirectory() as tmp:
        passwords = {
            "field": secrets.token_urlsafe(),
            "office": secrets.token_urlsafe(),
        }
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        scheme = "https" if tls else "http"
        origin = f"{scheme}://127.0.0.1:{port}"
        extra = []
        context = None
        if tls:
            cert, key = tmp + "/cert.pem", tmp + "/key.pem"
            subprocess.run(
                [
                    "openssl",
                    "req",
                    "-x509",
                    "-newkey",
                    "rsa:2048",
                    "-nodes",
                    "-subj",
                    "/CN=127.0.0.1",
                    "-addext",
                    "subjectAltName=IP:127.0.0.1",
                    "-keyout",
                    key,
                    "-out",
                    cert,
                    "-days",
                    "1",
                ],
                stderr=subprocess.DEVNULL,
                check=True,
            )
            extra = ["--ssl-certfile", cert, "--ssl-keyfile", key]
            context = ssl.create_default_context(cafile=cert)
        config = generate(passwords["field"], passwords["office"])
        env = dict(os.environ, **config, APP_ORIGIN=origin, DB_PATH=tmp + "/test.db")
        proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "backend.main:app",
                "--no-access-log",
                "--no-proxy-headers",
                "--port",
                str(port),
                *extra,
            ],
            cwd=ROOT,
            env=env,
        )
        try:
            for _ in range(120):
                if proc.poll() is not None:
                    raise RuntimeError("Server exited")
                try:
                    with urllib.request.urlopen(
                        origin + "/api/health", timeout=1, context=context
                    ) as r:
                        if r.status == 200:
                            break
                except OSError:
                    time.sleep(0.1)
            else:
                raise RuntimeError("Test server did not start")
            yield origin, passwords
        finally:
            proc.terminate()
            proc.wait(timeout=10)


def exercise(browser, width, origin, passwords):
    tls = origin.startswith("https:")
    # Trust the disposable self-signed certificate only in this local test context.
    page = browser.new_page(
        viewport={"width": width, "height": 844}, ignore_https_errors=tls
    )
    page.set_default_timeout(6500)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(origin)
    page.get_by_role("button", name="Sign in").wait_for()
    page.evaluate("""() => {
        sessionStorage.setItem('session', '{"token":"obsolete"}');
        localStorage.setItem('jansetu.field.draft.v1','{"citizen":"Legacy"}');
    }""")
    page.reload()
    page.get_by_role("button", name="Sign in").wait_for()
    assert page.evaluate(
        "!sessionStorage.getItem('session') && !localStorage.getItem('jansetu.field.draft.v1')"
    )

    def click(name):
        page.get_by_role("button", name=name, exact=True).click()

    def login(username):
        page.get_by_label("Account", exact=True).select_option(username)
        page.get_by_label("Password", exact=True).fill(passwords[username])
        with page.expect_response("**/api/login") as r:
            click("Sign in")
        assert r.value.ok, r.value.text()
        assert "token" not in r.value.json()
        cookie = page.context.cookies()[0]
        assert cookie["httpOnly"] and cookie["sameSite"] == "Strict"
        assert cookie["secure"] == tls
        assert cookie["name"] == ("__Host-jansetu" if tls else "jansetu_local")
        assert page.evaluate("document.cookie === '' && sessionStorage.length === 0")

    def fits():
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

    def draft():
        return page.evaluate("localStorage.getItem('jansetu.field.draft.v2')")

    fits()
    login("field")
    click("Bopodi")
    expect(page.get_by_label("Ward", exact=True)).to_have_value("3")
    page.get_by_label("Status", exact=True).select_option("Pending")
    page.locator("tbody tr").first.wait_for()
    fits()
    click("Add grievance")
    name = "Demo " + "".join(chr(65 + n % 26) for n in uuid.uuid4().bytes[:6])
    page.get_by_label("Citizen name").fill(name)
    page.get_by_label("Mobile number").fill("0000003456")
    page.locator("dialog select").nth(1).select_option("Roads")
    page.locator("dialog select").nth(2).select_option("Neutral")
    page.locator("textarea").fill("Test crossing")
    expect(page.locator("dialog [role=status]")).to_contain_text("Encrypted")
    encrypted = draft()
    assert set(json.loads(encrypted)) == {"iv", "data"}
    assert all(v not in encrypted for v in [name, "0000003456", "Test crossing"])
    page.reload()
    click("Add grievance")
    expect(page.get_by_label("Citizen name")).to_have_value(name)
    expect(page.get_by_label("Mobile number")).to_have_value("0000003456")
    expect(page.locator("textarea")).to_have_value("Test crossing")
    with page.expect_response("**/api/grievances") as r:
        click("Save grievance")
    assert r.value.status == 201 and r.value.json()["mobile"] == "******3456"
    click("Replay request")
    expect(page.locator("dialog").get_by_role("status")).to_contain_text("No duplicate")
    assert not draft()
    click("View tracker")
    page.get_by_label("Search").fill(name)
    expect(page.locator("tbody tr")).to_have_count(1)
    click("Resolve")
    click(name)
    expect(page.locator("dialog")).to_contain_text("Resolved")
    expect(page.locator("dialog")).not_to_contain_text("0000003456")
    click("Close")
    click("Reports")
    page.get_by_label("Ward", exact=True).select_option("3")
    page.locator(".ring").wait_for()
    fits()
    click("Add grievance")
    page.get_by_label("Citizen name").fill("Discard Me")
    expect(page.locator("dialog [role=status]")).to_contain_text("Encrypted")
    assert draft()
    click("Discard draft")
    assert not draft()
    click("Add grievance")
    page.get_by_label("Citizen name").fill(name)
    expect(page.locator("dialog [role=status]")).to_contain_text("Encrypted")
    click("Close")
    assert draft()
    click("Sign out")
    page.get_by_role("button", name="Sign in").wait_for()
    assert not draft() and not page.context.cookies()
    # Even if an old encrypted draft is put back, a new login cannot recover it.
    login("field")
    page.evaluate(
        "value => localStorage.setItem('jansetu.field.draft.v2', value)", encrypted
    )
    click("Add grievance")
    expect(page.locator("dialog [role=status]")).to_contain_text("unavailable")
    expect(page.get_by_label("Citizen name")).to_have_value("")
    assert not draft()
    click("Close")
    click("Sign out")
    login("office")
    click("Grievances")
    page.locator("tbody tr").first.wait_for()
    expect(page.get_by_text("Add grievance")).to_have_count(0)
    assert not errors, errors
    page.context.close()
    print(f"{width}px {origin.split(':')[0]} passed")


if __name__ == "__main__":
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.getenv("CHROMIUM") or None)
        for viewport in [375, 1440]:
            with server(tls=viewport == 1440) as (origin, passwords):
                exercise(browser, viewport, origin, passwords)
        browser.close()
