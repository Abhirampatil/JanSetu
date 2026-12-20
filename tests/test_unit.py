"""Exercise validation, security and business rules without HTTP or SQLite."""

import secrets
import time
import unittest
from unittest.mock import MagicMock, patch

import jwt
from fastapi import HTTPException, Response
from pydantic import ValidationError

from backend import security, service
from backend.configure import hasher
from backend.repository import safe_notes


class ValidationTests(unittest.TestCase):
    def ticket(self, **changes):
        fields = {
            "citizen": "  आशा पाटील  ",
            "mobile": "0000000001",
            "ward_id": 1,
            "category": "Roads",
            "sentiment": "Negative",
            "notes": "Repair this road",
        }
        return service.Ticket(**(fields | changes))

    def test_marathi_name_trimmed_and_mobile_keeps_leading_zeroes(self):
        ticket = self.ticket()
        self.assertEqual(ticket.citizen, "आशा पाटील")
        self.assertEqual(ticket.mobile, "0000000001")

    def test_mobile_requires_ten_ascii_digits(self):
        for value in ("123456789", "12345678901", "123456789a", 1234567890):
            with self.subTest(value=value), self.assertRaises(ValidationError):
                self.ticket(mobile=value)

    def test_name_must_contain_letters_and_no_digits(self):
        for value in ("---", "Asha2", "  "):
            with self.subTest(value=value), self.assertRaises(ValidationError):
                self.ticket(citizen=value)

    def test_status_and_version_contract(self):
        self.assertEqual(service.Update(status="Resolved", version=1).version, 1)
        for status, version in (("Closed", 1), ("Pending", 0), ("Pending", "1")):
            with (
                self.subTest(status=status, version=version),
                self.assertRaises(ValidationError),
            ):
                service.Update(status=status, version=version)

    def test_notes_redact_contact_number_but_keep_case_number(self):
        self.assertEqual(
            safe_notes("Case 123: call 00000-00001 now"),
            "Case 123: call [number removed] now",
        )


class SecurityTests(unittest.TestCase):
    def test_rolling_window_frees_only_the_oldest_slot(self):
        throttle = security.Throttle()
        with patch.object(security, "time") as clock:
            clock.monotonic.side_effect = [0, 20, 59.9, 60, 61, 80]
            delays = [throttle.retry_after("login", "peer", 2) for _ in range(6)]
        self.assertEqual(delays[:4], [0, 0, 1, 0])
        self.assertGreater(delays[4], 0)
        self.assertEqual(delays[5], 0)

    def test_peers_and_operation_groups_have_separate_budgets(self):
        limiter = security.Throttle()
        self.assertEqual(limiter.retry_after("login", "a", 1), 0)
        self.assertGreater(limiter.retry_after("login", "a", 1), 0)
        self.assertEqual(limiter.retry_after("login", "b", 1), 0)
        self.assertEqual(limiter.retry_after("logout", "a", 1), 0)

    def test_expired_jwt_rejected_even_with_a_live_session(self):
        auth = security.Security("https://example.test", secrets.token_urlsafe(48))
        now = int(time.time())
        session = security.Session("office", "Viewer", 2, now + 600, "csrf", None)
        auth.sessions["demo"] = session

        def token(exp):
            claims = {
                "sub": "office",
                "iat": now - 60,
                "exp": exp,
                "jti": "demo",
                "iss": security.ISSUER,
                "aud": security.AUDIENCE,
            }
            return jwt.encode(claims, auth.secret, algorithm="HS256")

        self.assertEqual(auth.lookup(token(now + 300)), ("demo", session))
        self.assertIsNone(auth.lookup(token(now - 1)))

    def test_prune_removes_expired_sessions_at_the_deadline(self):
        auth = security.Security("https://example.test", secrets.token_urlsafe(48))
        for sid, end in (("old", 99), ("due", 100), ("active", 101)):
            auth.sessions[sid] = security.Session(
                "office", "Viewer", 2, end, "csrf", None
            )
        with patch.object(security, "time") as clock:
            clock.time.return_value = 100
            auth.prune()
        self.assertEqual(set(auth.sessions), {"active"})

    def test_login_checks_hash_before_issuing_viewer_session(self):
        password = secrets.token_urlsafe()
        auth = security.Security("https://example.test", secrets.token_urlsafe(48))
        user = {"id": 2, "role": "Viewer", "password_hash": hasher.hash(password)}
        with patch.object(security.repo, "user", return_value=user):
            with self.assertRaises(HTTPException) as err:
                auth.login(
                    service.Login(username="office", password="wrong"), Response(), None
                )
            self.assertEqual(err.exception.status_code, 401)
            self.assertFalse(auth.sessions)
            result = auth.login(
                service.Login(username="office", password=password), Response(), None
            )
        self.assertEqual(result["role"], "Viewer")
        self.assertIsNone(result["draftKey"])


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.repo = MagicMock()
        self.enterContext(patch.object(service, "repo", self.repo))

    def test_analytics_weights_counts_and_voters_across_wards(self):
        self.repo.profile.return_value = {
            "wards": [
                {"id": 1, "voters": 100, "reached": 75},
                {"id": 2, "voters": 300, "reached": 75},
            ]
        }
        self.repo.stats.return_value = [
            {
                "ward_id": 1,
                "category": "Roads",
                "status": "Resolved",
                "sentiment": "Positive",
                "n": 2,
            },
            {
                "ward_id": 2,
                "category": "Roads",
                "status": "Pending",
                "sentiment": "Negative",
                "n": 1,
            },
        ]
        result = service.analytics(None)
        self.assertEqual(result["resolution"], 66.7)
        self.assertEqual(result["outreach"], 37.5)
        self.assertEqual(result["issues"], {"Roads": 3})
        self.assertEqual(result["sentiment"]["Negative"], 33.3)
        self.assertEqual(service.analytics(2)["pending"], 1)
        self.assertEqual(service.analytics(2)["total"], 1)

    def test_empty_ward_metrics_are_zero(self):
        self.repo.profile.return_value = {
            "wards": [{"id": 1, "voters": 0, "reached": 0}]
        }
        self.repo.stats.return_value = []
        result = service.analytics(1)
        self.assertEqual((result["resolution"], result["outreach"]), (0, 0))
        self.assertEqual(
            result["sentiment"], {"Positive": 0, "Neutral": 0, "Negative": 0}
        )

    def test_stale_version_does_not_write(self):
        self.repo.get.return_value = {"status": "Pending", "version": 3}
        with self.assertRaises(HTTPException) as err:
            service.update(7, service.Update(status="Resolved", version=2), 1)
        self.assertEqual(err.exception.status_code, 409)
        self.repo.change.assert_not_called()

    def test_same_status_does_not_generate_another_event(self):
        self.repo.get.return_value = {"status": "Pending", "version": 3}
        service.update(7, service.Update(status="Pending", version=3), 1)
        self.repo.change.assert_not_called()

    def test_retry_fingerprint_uses_normalized_fields_and_rejects_changed_notes(self):
        fields = {
            "citizen": "Demo User",
            "ward_id": 1,
            "category": "Roads",
            "sentiment": "Negative",
            "notes": "Repair road",
            "mobile": "0000000001",
        }
        self.repo.find_request.return_value = None
        self.repo.get.return_value = {"id": 7}
        self.repo.insert.return_value = 7
        key = "synthetic-request"
        service.create(service.Ticket(**fields), key, 1)
        digest = self.repo.insert.call_args.args[-1]
        self.repo.find_request.return_value = {"payload": digest, "id": 7}
        fields["citizen"] = "  Demo User  "
        self.assertEqual(
            service.create(service.Ticket(**fields), key, 1), ({"id": 7}, False)
        )
        fields["notes"] = "Different location"
        with self.assertRaises(HTTPException) as err:
            service.create(service.Ticket(**fields), key, 1)
        self.assertEqual(err.exception.status_code, 409)
        self.repo.insert.assert_called_once()
