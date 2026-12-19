import asyncio
import secrets
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi import Path as Param
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from . import repository as repo
from . import service as svc
from .security import Security, settings
from .seed import seed


async def expire_sessions(auth):
    while True:
        await asyncio.sleep(30)
        auth.prune()


@asynccontextmanager
async def lifespan(app):
    load_dotenv(".env", interpolate=False)
    origin, secret, hashes = settings()
    seed()
    repo.provision(hashes)
    auth = app.state.auth = Security(origin, secret)
    task = asyncio.create_task(expire_sessions(auth))
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
        auth.sessions.clear()


app = FastAPI(
    title="JanSetu",
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
    redirect_slashes=False,
)


def reject(status, detail, headers=None):
    return JSONResponse({"detail": detail}, status, headers=headers)


def guard(request, auth):
    path = request.url.path
    if path == "/api/health" and request.method == "GET":
        return None
    if request.headers.get("host", "").lower() != urlsplit(auth.origin).netloc.lower():
        return reject(400, "Unexpected host")
    if not path.startswith("/api/"):
        return None
    peer = request.client.host if request.client else "unknown"
    # Keep sign-out available even when the normal API budget is exhausted.
    is_logout = path == "/api/logout" and request.method == "POST"
    delay = (
        auth.throttle.retry_after("logout", peer, 30)
        if is_logout
        else auth.throttle.retry_after("api", peer, 120)
    )
    if not delay and path == "/api/login":
        delay = auth.throttle.retry_after("login", peer, 5)
    if delay:
        return reject(
            429, "Too many requests. Try again shortly.", {"Retry-After": str(delay)}
        )
    origin = request.headers.get("origin")
    if origin is not None and origin != auth.origin:
        return reject(403, "Unexpected origin")
    if request.method not in ("GET", "HEAD"):
        if (
            origin != auth.origin
            or request.headers.get("x-jansetu") != "1"
            or request.headers.get("sec-fetch-site", "same-origin") != "same-origin"
        ):
            return reject(403, "Same-origin request required")
        if (
            request.headers.get("content-type", "").split(";")[0].strip().lower()
            != "application/json"
        ):
            return reject(415, "Send a JSON request")
        # Bound deserialization and password work even for malformed payloads.
        size = request.headers.get("content-length", "")
        if (
            not size.isascii()
            or not size.isdigit()
            or len(size) > 5
            or int(size) > 16384
        ):
            return reject(413, "Request too large or missing length")
    return None


@app.middleware("http")
async def headers(request, call_next):
    auth = request.app.state.auth
    resp = guard(request, auth)
    if resp is None:
        resp = await call_next(request)
    resp.headers.update(
        {
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
            "Referrer-Policy": "no-referrer",
            "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
            "Cross-Origin-Resource-Policy": "same-origin",
            "Content-Security-Policy": (
                "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
            ),
        }
    )
    if auth.secure:
        resp.headers["Strict-Transport-Security"] = "max-age=31536000"
    return resp


@app.exception_handler(RequestValidationError)
async def invalid(req, error):
    if req.url.path == "/api/login":
        return reject(401, "Invalid credentials")
    e = error.errors()[0]
    # Avoid reflecting supplied field names, passwords, raw values or request bodies.
    field = next(
        (
            v
            for v in e["loc"]
            if v in svc.Ticket.model_fields or v in svc.Update.model_fields
        ),
        "Request",
    )
    msg = e["msg"] if field != "Request" else "Check the fields and try again"
    return reject(400, f"{field} — {msg}")


def current(request: Request):
    auth = request.app.state.auth
    record = auth.lookup(request.cookies.get(auth.cookie))
    if not record:
        raise HTTPException(401, "Sign in again to continue")
    sid, session = record
    user = repo.user(session.username)
    if (
        not user
        or not user["password_hash"]
        or user["id"] != session.uid
        or user["role"] != session.role
    ):
        auth.revoke(sid)
        raise HTTPException(401, "Account changed. Sign in again.")
    if request.method not in ("GET", "HEAD"):
        token = request.headers.get("x-csrf-token", "")
        if not token.isascii() or not secrets.compare_digest(token, session.csrf):
            raise HTTPException(403, "Session changed. Refresh and try again.")
    request.state.sid = sid
    return session


def writer(user=Depends(current)):
    if user.role != "Coordinator":
        raise HTTPException(403, "Coordinator access required")
    return user.uid


@app.get("/api/health")
def health():
    return {"ok": True}


@app.post("/api/login")
def login(body: svc.Login, request: Request, response: Response):
    auth = request.app.state.auth
    return auth.login(body, response, request.cookies.get(auth.cookie))


@app.get("/api/session")
def session(user=Depends(current)):
    return user.public()


@app.post("/api/logout")
def logout(request: Request, response: Response, user=Depends(current)):
    request.app.state.auth.logout(request.state.sid, response)
    return {"ok": True}


@app.get("/api/constituency")
def profile(user=Depends(current)):
    return repo.profile()


@app.get("/api/analytics")
def analytics(ward: int | None = None, user=Depends(current)):
    return svc.analytics(ward)


@app.get("/api/grievances")
def search(
    q: str = Query("", max_length=100),
    ward: int | None = Query(None, gt=0, lt=100000),
    status: svc.Status | None = None,
    page: int = Query(1, ge=1, le=1000000),
    size: int = Query(10, ge=1, le=100),
    user=Depends(current),
):
    result = repo.search(q.strip(), ward, status, page, size)
    if user.role == "Viewer":
        for item in result["items"]:
            item.pop("notes", None)
    return result


@app.post("/api/grievances", status_code=201)
def create(
    body: svc.Ticket,
    response: Response,
    idempotency_key: str = Header(pattern=r"^[a-zA-Z0-9_-]{8,128}$"),
    uid=Depends(writer),
):
    item, new = svc.create(body, idempotency_key, uid)
    if not new:
        response.status_code = 200
    response.headers["Idempotency-Replayed"] = str(not new).lower()
    return item


@app.patch("/api/grievances/{id}/status")
def status(body: svc.Update, id: int = Param(gt=0, lt=2**63), uid=Depends(writer)):
    return svc.update(id, body, uid)


@app.get("/api/grievances/{id}/history")
def history(id: int = Param(gt=0, lt=2**63), user=Depends(current)):
    items = repo.history(id)
    if not items:
        raise HTTPException(404, "Grievance not found")
    return items


dist = Path(__file__).resolve().parents[1] / "frontend/dist"
if dist.exists():
    app.mount("/", StaticFiles(directory=dist, html=True))
