import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import (
    Depends,
    FastAPI,
    Header,
    HTTPException,
    Query,
    Response,
)
from fastapi import Path as Param
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.security import HTTPBearer
from fastapi.staticfiles import StaticFiles

from . import repository as repo
from . import service as svc
from .seed import seed


@asynccontextmanager
async def lifespan(app):
    seed()
    yield


app = FastAPI(title="JanSetu", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(filter(None, os.getenv("CORS_ORIGINS", "").split(","))),
    allow_methods=["GET", "POST", "PATCH"],
    allow_headers=["Authorization", "Idempotency-Key", "Content-Type"],
)


@app.middleware("http")
async def headers(request, call_next):
    resp = await call_next(request)
    resp.headers["Cache-Control"] = "no-store"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    if request.url.path not in ["/docs", "/redoc"]:
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'"
        )
    return resp


@app.exception_handler(RequestValidationError)
async def invalid(req, error):
    e = error.errors()[0]
    return JSONResponse({"detail": f"{e['loc'][-1]} — {e['msg']}"}, 400)


def current(auth=Depends(HTTPBearer(auto_error=False))):
    if not auth:
        raise HTTPException(401, "Sign in required")
    return svc.authenticate(auth.credentials)


def writer(user=Depends(current)):
    if user["role"] != "Coordinator":
        raise HTTPException(403, "Coordinator access required")
    return user["id"]


@app.get("/api/health")
def health():
    return {"ok": True, "demo": svc.DEMO}


@app.post("/api/login")
def login(body: svc.Login):
    return svc.login(body)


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
    return repo.search(q.strip(), ward, status, page, size)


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
