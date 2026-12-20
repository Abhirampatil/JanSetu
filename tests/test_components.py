"""Real React components in Chromium. No FastAPI server, credentials or database."""

import os
import subprocess
import time
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"
DIST = FRONTEND / "dist"
ORIGIN = "https://jansetu.test"

WARD = {
    "id": 2,
    "name": "Test Ward",
    "voters": 100,
    "booths": 2,
    "reached": 50,
    "outreach": 50,
    "total": 4,
    "pending": 1,
    "resolved": 3,
    "issues": {"Roads": 4},
}

ANALYTICS = {
    "wards": [WARD],
    "total": 4,
    "pending": 1,
    "resolved": 3,
    "resolution": 75,
    "outreach": 50,
    "sentiment": {"Negative": 100},
    "issues": {"Roads": 4},
}

CASE = {
    "id": 17,
    "citizen": "Demo User",
    "ward": WARD["name"],
    "mobile": "******0001",
    "category": "Roads",
    "sentiment": "Negative",
    "created": "2026-01-01 09:00:00",
    "status": "Pending",
    "version": 3,
}


class Components(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not (DIST / "main.js").exists():
            raise RuntimeError("Run npm --prefix frontend run build first")

        modules = FRONTEND / "node_modules"
        cls.bundle = subprocess.check_output(
            [modules / ".bin/esbuild", "tests/mount.jsx", "--bundle", "--minify"],
            cwd=ROOT,
            env=dict(os.environ, NODE_PATH=str(modules)),
        )

        pw = sync_playwright().start()
        cls.addClassCleanup(pw.stop)

        cls.browser = pw.chromium.launch(
            executable_path=os.getenv("CHROMIUM") or None
        )
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.page = self.browser.new_page()
        self.addCleanup(self.page.close)
        self.page.set_default_timeout(10000)

        self.errors = []
        self.calls = []

        self.page.on("pageerror", lambda error: self.errors.append(str(error)))

        self.responses = {
            "/api/grievances": (200, {"total": 1, "items": [CASE]}),
            "/api/analytics": (200, ANALYTICS),
            "/api/session": (401, {}),
        }

        self.page.route("**/*", self.respond)

    def tearDown(self):
        self.assertEqual(self.errors, [])

    def respond(self, route):
        req = route.request
        url = urlsplit(req.url)

        if url.netloc != "jansetu.test":
            self.errors.append("Unexpected external request")
            return route.abort()

        if url.path == "/component":
            return route.fulfill(
                content_type="text/html",
                body=(
                    '<link rel="stylesheet" href="/main.css"><div id="root"></div>'
                    '<script src="/mount.js"></script>'
                ),
            )

        if url.path == "/mount.js":
            return route.fulfill(
                content_type="application/javascript", body=self.bundle
            )

        if url.path.startswith("/api/"):
            self.calls.append(req)

            if url.path not in self.responses:
                self.errors.append(f"Unexpected API request: {url.path}")

            code, data = self.responses.get(url.path, (500, {}))
            return route.fulfill(status=code, json=data)

        name = Path(url.path).name or "index.html"

        if name == "favicon.ico":
            return route.fulfill(status=204)

        return route.fulfill(path=DIST / name)

    def mount(self, view):
        self.page.goto(ORIGIN + "/component?view=" + view)

    def button(self, name):
        return self.page.get_by_role("button", name=name, exact=True)

    def test_password_visibility(self):
        self.page.goto(ORIGIN)

        password = self.page.locator("#password")
        password.fill("synthetic")

        expect(password).to_have_attribute("type", "password")

        self.button("Show password").press("Enter")
        expect(password).to_have_attribute("type", "text")

        self.button("Hide password").click()
        expect(password).to_have_attribute("type", "password")
        expect(password).to_have_value("synthetic")

        self.button("Show password").click()
        self.page.locator("#user").select_option("office")
        expect(password).to_have_attribute("type", "password")

    def test_login_form_requires_password_and_offers_both_accounts(self):
        self.page.goto(ORIGIN)

        expect(self.page.get_by_label("Account").locator("option")).to_have_text(
            ["Coordinator", "Viewer"]
        )

        self.button("Sign in").click()

        self.assertTrue(
            self.page.get_by_label("Password", exact=True).evaluate(
                "e => e.validity.valueMissing"
            )
        )

        self.assertEqual([r.method for r in self.calls], ["GET"])

    def test_invalid_login_clears_password_and_shows_error(self):
        self.responses["/api/login"] = (401, {"detail": "Invalid credentials"})

        self.page.goto(ORIGIN)
        self.page.get_by_label("Account").select_option("office")

        password = self.page.get_by_label("Password", exact=True)
        password.fill("synthetic")

        self.button("Show password").click()
        self.button("Sign in").click()

        expect(self.page.get_by_role("alert")).to_have_text("Invalid credentials")
        expect(password).to_have_value("")
        expect(password).to_have_attribute("type", "password")

        self.assertEqual(self.calls[-1].post_data_json["username"], "office")

    def test_viewer_theme_survives_reload_without_exposing_add(self):
        self.responses["/api/session"] = (
            200,
            {
                "username": "office",
                "role": "Viewer",
                "csrf": "test",
                "expires": int(time.time()) + 600,
            },
        )

        self.responses["/api/constituency"] = (
            200,
            {
                "leader": "Demo",
                "constituency": "District",
                "city": "Pune",
                "voters": 100,
                "booths": 2,
                "wards": [WARD],
            },
        )

        self.page.goto(ORIGIN)

        expect(self.button("Test Ward")).to_be_visible()
        expect(self.button("Add grievance")).to_have_count(0)

        self.button("Switch to dark mode").click()
        expect(self.page.locator("html")).to_have_attribute("data-theme", "dark")

        self.page.reload()

        expect(self.button("Switch to light mode")).to_be_visible()
        expect(self.page.locator("html")).to_have_attribute("data-theme", "dark")

    def test_report_renders_metrics_and_opens_selected_ward(self):
        self.mount("report")

        expect(self.page.locator(".cards strong")).to_have_text(
            ["50%", "4", "3", "1"]
        )

        self.button("Test Ward").click()

        expect(self.page.get_by_test_id("navigation")).to_have_text(
            "Grievances/2"
        )

    def test_resolution_text_has_readable_contrast_in_both_themes(self):
        self.mount("report")

        label = self.page.locator(".ring strong")
        expect(label).to_have_text("75%")

        for theme in ("light", "dark"):
            self.page.evaluate(
                "t => document.documentElement.dataset.theme = t", theme
            )

            # Sample after transitions complete, using actual computed foreground/background.
            label.evaluate("e => e.getAnimations().forEach(a => a.finish())")

            ratio = label.evaluate("""e => {
                const lum = css => {
                    const [r,g,b] = css.match(/[0-9.]+/g).slice(0,3).map(x => {
                        const v = x / 255;
                        return v <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4;
                    });
                    return .2126*r + .7152*g + .0722*b;
                };
                const s = getComputedStyle(e);
                const a = lum(s.color), b = lum(s.backgroundColor);
                return (Math.max(a,b) + .05) / (Math.min(a,b) + .05);
            }""")

            self.assertGreaterEqual(ratio, 4.5, theme)

    def test_invalid_mobile_and_missing_ward_block_intake(self):
        self.mount("add")

        mobile = self.page.get_by_placeholder("10 digits")
        mobile.fill("123")

        self.assertTrue(mobile.evaluate("e => e.validity.patternMismatch"))

        mobile.fill("0000000001")

        self.assertTrue(mobile.evaluate("e => e.checkValidity()"))

        ward = self.page.get_by_label("Ward")

        self.assertTrue(ward.evaluate("e => e.validity.valueMissing"))

        ward.select_option("2")

        self.assertTrue(ward.evaluate("e => e.checkValidity()"))

    def test_read_only_tracker_hides_status_action(self):
        self.mount("tracker")

        expect(self.button("Demo User")).to_be_visible()
        expect(self.button("Resolve")).to_have_count(0)

    def test_coordinator_sends_current_version_on_resolve(self):
        self.responses["/api/grievances/17/status"] = (200, {})

        self.mount("tracker&write")

        with self.page.expect_request("**/17/status") as sent:
            self.button("Resolve").click()

        self.assertEqual(sent.value.method, "PATCH")

        self.assertEqual(
            sent.value.post_data_json, {"status": "Resolved", "version": 3}
        )

    def test_tracker_recovers_after_retry(self):
        self.responses["/api/grievances"] = (500, {"detail": "Unable to load cases"})

        self.mount("tracker")

        expect(self.page.get_by_text("Unable to load cases")).to_be_visible()

        self.responses["/api/grievances"] = (200, {"total": 0, "items": []})

        self.button("Retry").click()

        expect(
            self.page.get_by_text("No matching grievances", exact=False)
        ).to_be_visible()

    def test_search_waits_for_the_last_keystroke(self):
        self.page.clock.install()

        self.mount("tracker")

        expect(self.button("Demo User")).to_be_visible()

        self.page.clock.pause_at(self.page.evaluate("Date.now() + 1000"))

        search = self.page.get_by_role("searchbox")
        search.fill("Ro")

        self.page.clock.run_for(150)

        search.fill("Road")

        self.page.clock.run_for(239)

        self.assertEqual(len(self.calls), 1)

        with self.page.expect_response("**/grievances?*") as sent:
            self.page.clock.run_for(1)

        self.assertEqual(parse_qs(urlsplit(sent.value.url).query)["q"], ["Road"])
        self.assertEqual(len(self.calls), 2)

    def test_loading_indicator(self):
        self.mount("wait")

        expect(self.page.get_by_text("Loading…")).to_be_visible()