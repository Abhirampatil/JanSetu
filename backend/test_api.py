import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from fastapi.testclient import TestClient

from .main import app, seed, svc


class Api(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(os.environ, DB_PATH=tmp.name + "/test.db")
        env.start()
        self.addCleanup(env.stop)
        demo = patch.object(svc, "DEMO", True)
        demo.start()
        self.addCleanup(demo.stop)
        seed()
        self.c = TestClient(app)
        self.url = "/api/grievances"
        self.data = dict(
            citizen="आशा पाटील",
            mobile="0000000000",
            category="Roads",
            ward_id=2,
            sentiment="Neutral",
            notes="Test street",
        )
        self.h = {**self.auth("field"), "Idempotency-Key": "request_0001"}

    def auth(self, u):
        token = self.c.post("/api/login", json={"username": u}).json()["token"]
        return {"Authorization": "Bearer " + token}

    def post(self, **kw):
        return self.c.post(self.url, headers=self.h, json={**self.data, **kw})

    def test_validation(self):
        for invalid in [
            dict(mobile="123"),
            dict(ward_id=99),
            dict(ward_id="2"),
            dict(citizen="  "),
            dict(status="Resolved"),
            dict(notes=" "),
        ]:
            self.assertEqual(self.post(**invalid).status_code, 400)

    def test_retry(self):
        with ThreadPoolExecutor(4) as pool:
            replies = list(pool.map(lambda _: self.post(), range(4)))
        self.assertEqual(sorted(r.status_code for r in replies), [200, 200, 200, 201])
        self.assertEqual(len({r.json()["id"] for r in replies}), 1)
        self.assertEqual(self.post(notes="Changed").status_code, 409)

    def test_permissions(self):
        url = self.url + "/1/status"
        body = {"status": "Resolved"}
        self.assertEqual(self.c.patch(url, json=body).status_code, 401)
        self.assertEqual(
            self.c.patch(url, json=body, headers=self.auth("office")).status_code, 403
        )
        self.assertEqual(
            self.c.patch(
                self.url + "/999/status", json=body, headers=self.h
            ).status_code,
            404,
        )
        self.assertEqual(
            self.c.get(
                self.url, headers={"Authorization": "Bearer invalid"}
            ).status_code,
            401,
        )

    def test_change(self):
        id = self.post().json()["id"]
        path = f"{self.url}/{id}"
        body = dict(status="Resolved", version=1)
        for code in (200, 409):
            self.assertEqual(
                self.c.patch(path + "/status", json=body, headers=self.h).status_code,
                code,
            )
        self.assertEqual(len(self.c.get(path + "/history", headers=self.h).json()), 2)

    def test_seed_and_filters(self):
        seed()
        self.assertEqual(self.c.get(self.url, headers=self.h).json()["total"], 184)
        self.post()
        self.assertEqual(
            self.c.get(
                self.url + "?q=आशा&ward=2&status=Pending", headers=self.h
            ).json()["total"],
            1,
        )
        a = self.c.get("/api/analytics", headers=self.h).json()
        self.assertEqual(a["pending"] + a["resolved"], 185)
        self.assertEqual(sum(a["issues"].values()), 185)

    def test_private_mode(self):
        import secrets

        password = secrets.token_urlsafe()
        with (
            patch.object(svc, "DEMO", False),
            patch.dict(os.environ, COORDINATOR_PASSWORD=password),
        ):
            self.assertEqual(
                self.c.post("/api/login", json={"username": "field"}).status_code, 401
            )
            self.assertEqual(
                self.c.post(
                    "/api/login", json={"username": "field", "password": password}
                ).status_code,
                200,
            )

    def test_missing_key_and_read_only_create(self):
        self.assertEqual(
            self.c.post(
                self.url, json=self.data, headers=self.auth("field")
            ).status_code,
            400,
        )
        self.assertEqual(
            self.c.post(
                self.url, json=self.data, headers={**self.h, **self.auth("office")}
            ).status_code,
            403,
        )

    def test_ward_metrics(self):
        report = self.c.get("/api/analytics?ward=3", headers=self.h).json()
        self.assertEqual(report["pending"], 15)
        self.assertEqual(report["outreach"], 55.6)
        self.assertAlmostEqual(sum(report["sentiment"].values()), 100, delta=0.2)
        self.assertEqual(
            self.c.get(self.url + "?q=%27%20OR%201=1", headers=self.h).json()["total"],
            0,
        )
