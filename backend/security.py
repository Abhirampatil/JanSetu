"""Single-process authentication, revocable sessions and request throttles."""

import base64
import os
import secrets
import time
from collections import deque
from dataclasses import dataclass
from threading import BoundedSemaphore, Lock
from urllib.parse import urlsplit

import jwt
from argon2 import Type, extract_parameters
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import HTTPException

from . import repository as repo
from .configure import hasher

LIFETIME = 1800
ISSUER = "jansetu"
AUDIENCE = "jansetu-web"


def settings():
    if any(
        os.getenv(k) for k in ("DEMO_MODE", "COORDINATOR_PASSWORD", "VIEWER_PASSWORD")
    ):
        raise RuntimeError(
            "Remove legacy demo and plaintext settings. Run python -m backend.configure."
        )
    origin = (os.getenv("APP_ORIGIN") or os.getenv("RENDER_EXTERNAL_URL") or "").rstrip(
        "/"
    )
    url = urlsplit(origin)
    local = url.hostname in ("localhost", "127.0.0.1", "::1")
    if (
        not url.hostname
        or url.username is not None
        or url.password is not None
        or origin != f"{url.scheme}://{url.netloc}"
        or not (url.scheme == "https" or (url.scheme == "http" and local))
        or (os.getenv("RENDER") and url.scheme != "https")
    ):
        raise RuntimeError(
            "Set APP_ORIGIN to one HTTPS origin or a local loopback URL."
        )
    secret = os.getenv("JWT_SECRET", "")
    if len(secret.encode()) < 32 or len(set(secret)) < 12:
        raise RuntimeError("Provision a fresh random JWT_SECRET.")
    hashes = {
        u: os.getenv(k, "")
        for u, k in (("field", "COORDINATOR_HASH"), ("office", "VIEWER_HASH"))
    }
    for encoded in hashes.values():
        try:
            p = extract_parameters(encoded)
        except (InvalidHashError, ValueError, TypeError) as exc:
            raise RuntimeError(
                "Missing or invalid password hash. Run python -m backend.configure."
            ) from exc
        if (
            p.type != Type.ID
            or p.version != 19
            or p.salt_len < 16
            or p.hash_len < 32
            or not 19456 <= p.memory_cost <= 65536
            or not 2 <= p.time_cost <= 6
            or not 1 <= p.parallelism <= 4
        ):
            raise RuntimeError("Use hashes from python -m backend.configure.")
    if hashes["field"] == hashes["office"]:
        raise RuntimeError("Provide separate credentials.")
    return origin, secret, hashes


class Throttle:
    """Bounded rolling windows. Keys come from the socket peer or a fixed account list."""

    def __init__(self):
        self.windows = {}
        self.lock = Lock()

    def retry_after(self, group, key, limit):
        now = time.monotonic()
        with self.lock:
            k = (group, key)
            if k not in self.windows and len(self.windows) >= 4096:
                self.windows = {
                    a: q for a, q in self.windows.items() if q[-1] > now - 60
                }
                if len(self.windows) >= 4096:
                    return 60
            attempts = self.windows.setdefault(k, deque())
            while attempts and attempts[0] <= now - 60:
                attempts.popleft()
            if len(attempts) >= limit:
                return max(1, int(attempts[0] + 60 - now) + 1)
            attempts.append(now)
            return 0


@dataclass(frozen=True)
class Session:
    username: str
    role: str
    uid: int
    expires: int
    csrf: str
    draft_key: str | None

    def public(self):
        return dict(
            username=self.username,
            role=self.role,
            expires=self.expires,
            csrf=self.csrf,
            draftKey=self.draft_key,
        )


class Security:
    def __init__(self, origin, secret):
        self.origin = origin
        self.secure = origin.startswith("https://")
        self.cookie = "__Host-jansetu" if self.secure else "jansetu_local"
        self.secret = secret
        self.throttle = Throttle()
        self.verifiers = BoundedSemaphore(2)
        self.sessions = {}
        self.lock = Lock()

    def login(self, body, response, previous):
        delay = self.throttle.retry_after("account", body.username, 15)
        if delay or not self.verifiers.acquire(blocking=False):
            raise HTTPException(
                429,
                "Please wait before signing in again.",
                headers={"Retry-After": str(delay or 2)},
            )
        try:
            user = repo.user(body.username)
            if not user or not user["password_hash"]:
                raise HTTPException(401, "Invalid credentials")
            try:
                hasher.verify(user["password_hash"], body.password.get_secret_value())
            except (InvalidHashError, VerificationError):
                raise HTTPException(401, "Invalid credentials") from None
        finally:
            self.verifiers.release()
        now = int(time.time())
        sid = secrets.token_urlsafe(32)
        draft_key = (
            base64.b64encode(secrets.token_bytes(32)).decode()
            if user["role"] == "Coordinator"
            else None
        )
        session = Session(
            body.username,
            user["role"],
            user["id"],
            now + LIFETIME,
            secrets.token_urlsafe(32),
            draft_key,
        )
        claims = dict(
            sub=body.username,
            exp=session.expires,
            iat=now,
            jti=sid,
            iss=ISSUER,
            aud=AUDIENCE,
        )
        token = jwt.encode(claims, self.secret, algorithm="HS256")
        old = self.lookup(previous)
        with self.lock:
            if old:
                self.sessions.pop(old[0], None)
            self.sessions[sid] = session
        response.set_cookie(
            self.cookie,
            token,
            max_age=LIFETIME,
            secure=self.secure,
            httponly=True,
            samesite="strict",
            path="/",
        )
        return session.public()

    def lookup(self, token):
        if not token:
            return None
        try:
            claims = jwt.decode(
                token,
                self.secret,
                algorithms=["HS256"],
                issuer=ISSUER,
                audience=AUDIENCE,
                options={"require": ["exp", "iat", "sub", "jti"]},
            )
        except jwt.InvalidTokenError:
            return None
        sid = claims["jti"]
        with self.lock:
            session = self.sessions.get(sid)
        if (
            session
            and session.username == claims["sub"]
            and session.expires > time.time()
        ):
            return sid, session
        return None

    def prune(self):
        now = time.time()
        with self.lock:
            self.sessions = {k: v for k, v in self.sessions.items() if v.expires > now}

    def revoke(self, sid):
        with self.lock:
            self.sessions.pop(sid, None)

    def logout(self, sid, response):
        self.revoke(sid)
        response.delete_cookie(
            self.cookie, path="/", secure=self.secure, httponly=True, samesite="strict"
        )
