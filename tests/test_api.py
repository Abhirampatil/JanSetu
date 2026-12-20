import os
import secrets
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend import repository as repo
from backend.configure import generate, hasher
from backend.main import app, seed
from backend.security import Throttle, settings


class Api(unittest.TestCase):
    origin = "https://jan.example.test"
    url = "/api/grievances"

    @classmethod
    def setUpClass(cls):
        cls.pw = {"field": secrets.token_urlsafe(), "office": secrets.token_urlsafe()}
        cls.config = generate(cls.pw["field"], cls.pw["office"])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(
            os.environ,
            {
                **self.config,
                "DB_PATH": tmp.name + "/test.db",
                "APP_ORIGIN": self.origin,
            },
            clear=True,
        )
        env.start()
        self.addCleanup(env.stop)
        self.c = self.enterContext(TestClient(app, base_url=self.origin))
        self.c.headers.update({"Origin": self.origin, "X-JanSetu": "1"})
        self.data = {
            "citizen": "आशा पाटील",
            "mobile": "0000005678",
            "category": "Roads",
            "ward_id": 2,
            "sentiment": "Neutral",
            "notes": "Test street",
        }
        self.h = {"Idempotency-Key": "request_0001"}

    def login(self, u="field"):
        res = self.c.post("/api/login", json={"username": u, "password": self.pw[u]})
        self.assertEqual(res.status_code, 200, res.text)
        self.c.headers["X-CSRF-Token"] = res.json()["csrf"]
        return res

    def post(self, **kw):
        return self.c.post(self.url, headers=self.h, json={**self.data, **kw})

    def test_validation(self):
        self.login()
        for invalid in [
            {"mobile": "123"},
            {"ward_id": 99},
            {"ward_id": "2"},
            {"citizen": "  "},
            {"status": "Resolved"},
            {"notes": " "},
            {"mobile": "12345678901"},
        ]:
            res = self.post(**invalid)
            self.assertEqual(res.status_code, 400)
            self.assertNotIn("12345678901", res.text)
        self.assertEqual(self.c.post(self.url, json=self.data).status_code, 400)
        self.assertEqual(self.post(notes="x" * 17000).status_code, 413)

    def test_retry(self):
        self.login()
        with ThreadPoolExecutor(4) as pool:
            replies = list(pool.map(lambda _: self.post(), range(4)))
        self.assertEqual(sorted(r.status_code for r in replies), [200, 200, 200, 201])
        self.assertEqual(len({r.json()["id"] for r in replies}), 1)
        self.assertEqual(self.post(notes="Changed").status_code, 409)

    def test_permissions(self):
        url = self.url + "/1/status"
        body = {"status": "Resolved", "version": 1}
        self.assertEqual(self.c.patch(url, json=body).status_code, 401)
        self.assertEqual(self.post().status_code, 401)
        self.assertEqual(
            self.c.get(self.url, headers={"Authorization": "Bearer old"}).status_code,
            401,
        )
        response = self.login("office")
        self.assertIsNone(response.json()["draftKey"])
        self.assertEqual(self.c.patch(url, json=body).status_code, 403)
        self.assertEqual(self.post().status_code, 403)
        self.login()
        self.assertEqual(
            self.c.patch(self.url + "/999/status", json=body).status_code, 404
        )

    def test_change(self):
        self.login()
        case = self.post().json()["id"]
        path = f"{self.url}/{case}"
        body = {"status": "Resolved", "version": 1}
        self.assertEqual(
            self.c.patch(path + "/status", json={"status": "Resolved"}).status_code, 400
        )
        for code in (200, 409):
            self.assertEqual(
                self.c.patch(path + "/status", json=body).status_code, code
            )
        self.assertEqual(len(self.c.get(path + "/history").json()), 2)

    def test_seed_and_filters(self):
        self.login()
        seed()
        self.assertEqual(self.c.get(self.url).json()["total"], 184)
        self.post()
        self.assertEqual(
            self.c.get(self.url + "?q=आशा&ward=2&status=Pending").json()["total"], 1
        )
        a = self.c.get("/api/analytics").json()
        self.assertEqual(a["pending"] + a["resolved"], 185)
        self.assertEqual(sum(a["issues"].values()), 185)

    def test_ward_metrics(self):
        self.login()
        report = self.c.get("/api/analytics?ward=3").json()
        self.assertEqual(report["pending"], 15)
        self.assertEqual(report["outreach"], 55.6)
        self.assertAlmostEqual(sum(report["sentiment"].values()), 100, delta=0.2)
        self.assertEqual(self.c.get(self.url + "?q=%27%20OR%201=1").json()["total"], 0)

    def test_required_password_and_stored_hashes(self):
        for body in (
            {"username": "field"},
            {"username": "office", "password": ""},
            {"username": "field", "password": self.pw["office"]},
        ):
            r = self.c.post("/api/login", json=body)
            self.assertEqual(r.status_code, 401)
            self.assertEqual(r.json(), {"detail": "Invalid credentials"})
            self.assertFalse(r.cookies)
        for u in self.pw:
            encoded = repo.user(u)["password_hash"]
            self.assertTrue(encoded.startswith("$argon2id$"))
            self.assertTrue(hasher.verify(encoded, self.pw[u]))
            self.assertNotIn(self.pw[u], encoded)

    def test_closed_config(self):
        for bad in [
            {"DEMO_MODE": "true"},
            {"COORDINATOR_PASSWORD": "obsolete"},
            {"JWT_SECRET": ""},
            {"COORDINATOR_HASH": ""},
            {"VIEWER_HASH": "plaintext"},
            {"APP_ORIGIN": "http://jan.example.test"},
            {"APP_ORIGIN": "https://example.test/path"},
        ]:
            with patch.dict(os.environ, bad), self.assertRaises(RuntimeError):
                settings()

    def test_cookie_and_headers(self):
        response = self.login()
        self.assertNotIn("token", response.json())
        self.assertNotIn(self.pw["field"], response.text)
        cookie = response.headers["set-cookie"].lower()
        for flag in [
            "__host-jansetu=",
            "secure",
            "httponly",
            "samesite=strict",
            "max-age=1800",
            "path=/",
        ]:
            self.assertIn(flag, cookie)
        self.assertNotIn("domain=", cookie)
        self.assertEqual(self.c.get("/api/session").json(), response.json())
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertIn(
            "frame-ancestors 'none'", response.headers["content-security-policy"]
        )
        self.assertIn("strict-transport-security", response.headers)

    def test_logout_revokes_cookie_and_draft_key(self):
        a = self.login().json()
        old = self.c.cookies.get("__Host-jansetu")
        self.assertEqual(self.c.post("/api/logout", json={}).status_code, 200)
        self.assertFalse(self.c.cookies)
        self.assertEqual(
            self.c.get(
                "/api/session", headers={"Cookie": "__Host-jansetu=" + old}
            ).status_code,
            401,
        )
        b = self.login().json()
        self.assertNotEqual(a["draftKey"], b["draftKey"])
        self.assertNotEqual(a["csrf"], b["csrf"])

    def test_expired_session(self):
        session = self.login().json()
        with patch("backend.security.time.time", return_value=session["expires"] + 1):
            app.state.auth.prune()
            self.assertFalse(app.state.auth.sessions)
            self.assertEqual(self.c.get(self.url).status_code, 401)

    def test_csrf_and_same_origin(self):
        self.assertEqual(
            self.c.post(
                "/api/login", json={}, headers={"Origin": "https://foreign.example"}
            ).status_code,
            403,
        )
        self.login()
        for h in [
            {"Origin": "https://other.example"},
            {"X-CSRF-Token": ""},
            {"X-JanSetu": ""},
            {"Sec-Fetch-Site": "cross-site"},
        ]:
            self.assertEqual(
                self.c.post(
                    self.url, json=self.data, headers={**self.h, **h}
                ).status_code,
                403,
            )
        self.assertEqual(
            self.c.post(
                "/api/logout", json={}, headers={"X-CSRF-Token": "bad"}
            ).status_code,
            403,
        )
        self.assertEqual(
            self.c.get(self.url, headers={"Host": "other.example"}).status_code, 400
        )
        self.assertEqual(self.c.get(self.url).json()["total"], 184)

    def test_mask_every_case_response(self):
        self.login()
        number = self.data["mobile"]
        notes = "Contact " + number + " tomorrow"
        created = self.post(notes=notes)
        case = created.json()["id"]
        path = f"{self.url}/{case}"
        for response in [
            created,
            self.post(notes=notes),
            self.c.get(self.url),
            self.c.patch(path + "/status", json={"status": "Resolved", "version": 1}),
            self.c.get(path + "/history"),
        ]:
            self.assertTrue(response.is_success)
            self.assertNotIn(number, response.text)
            self.assertNotIn("password_hash", response.text)
        self.assertEqual(created.json()["mobile"], "******5678")
        self.login("office")
        first = self.c.get(self.url).json()["items"][0]
        self.assertNotIn("notes", first)
        self.assertEqual(first["mobile"], "******5678")

    def test_login_throttle(self):
        for i in range(6):
            res = self.c.post(
                "/api/login",
                json={"username": "field", "password": "wrong"},
                headers={"X-Forwarded-For": f"192.0.2.{i}"},
            )
            self.assertEqual(res.status_code, 401 if i < 5 else 429)
        self.assertGreater(int(res.headers["retry-after"]), 0)

    def test_api_throttle(self):
        for _ in range(120):
            self.assertEqual(self.c.get("/api/session").status_code, 401)
        r = self.c.get("/api/session")
        self.assertEqual(r.status_code, 429)
        self.assertTrue(r.headers["retry-after"].isdigit())
        self.assertEqual(self.c.get("/api/health").status_code, 200)

    def test_window_reopens(self):
        limiter = Throttle()
        with patch("backend.security.time.monotonic", side_effect=[0, 1, 2, 61]):
            self.assertEqual(limiter.retry_after("login", "one", 1), 0)
            self.assertGreater(limiter.retry_after("login", "one", 1), 0)
            self.assertEqual(limiter.retry_after("login", "two", 1), 0)
            self.assertEqual(limiter.retry_after("login", "one", 1), 0)

    def test_legacy_database_preserved(self):
        with (
            tempfile.TemporaryDirectory() as d,
            patch.dict(os.environ, DB_PATH=d + "/legacy.db"),
        ):
            db = sqlite3.connect(os.environ["DB_PATH"])
            db.executescript("""CREATE TABLE users(id INTEGER PRIMARY KEY,username TEXT UNIQUE,role TEXT);
                                INSERT INTO users VALUES(1,'field','Coordinator');""")
            db.close()
            seed()
            repo.provision({"field": self.config["COORDINATOR_HASH"]})
            seed()
            self.assertEqual(
                repo.user("field")["password_hash"], self.config["COORDINATOR_HASH"]
            )
            self.assertEqual(repo.search("", None, None, 1, 8)["total"], 184)

    def test_signout_has_separate_rate_budget(self):
        self.login()
        for _ in range(119):
            app.state.auth.throttle.retry_after("api", "testclient", 120)
        self.assertEqual(self.c.get("/api/session").status_code, 429)
        self.assertEqual(self.c.post("/api/logout", json={}).status_code, 200)
        self.assertFalse(self.c.cookies)

    def test_role_change_invalidates_existing_session(self):
        self.login()
        with repo.connect(True) as db:
            db.execute("UPDATE users SET role='Viewer' WHERE username='field'")
        self.assertEqual(self.post().status_code, 401)
        self.assertFalse(app.state.auth.sessions)
        self.assertEqual(self.login().json()["role"], "Viewer")
        self.assertEqual(self.post().status_code, 403)

    def test_account_limit_across_peers(self):
        for _ in range(15):
            app.state.auth.throttle.retry_after("account", "field", 15)
        r = self.c.post(
            "/api/login", json={"username": "field", "password": self.pw["field"]}
        )
        self.assertEqual(r.status_code, 429)
        self.assertFalse(self.c.cookies)
        self.assertEqual(self.login("office").json()["role"], "Viewer")
