from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import BASE_DIR, settings
from .db import Base, SessionLocal, engine
from .routers import admin, auth, participant, quick, sessions
from .seed import seed

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

def init_db() -> None:
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        seed(db)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if not settings.ON_VERCEL:
        init_db()
    yield


if settings.ON_VERCEL:  # serverless runtimes may skip lifespan events; initialise on cold start
    init_db()


app = FastAPI(title="Enablid API", version="1.0.0", lifespan=lifespan,
              description="Research platform for analysing writing process (keystrokes) and product (text).")

app.include_router(auth.router)
app.include_router(participant.router)
app.include_router(sessions.router)
app.include_router(admin.router)
app.include_router(quick.router)

STATIC = BASE_DIR / "static"


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    if request.url.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
    else:  # pages and static assets: always revalidate (ETag) so updates show immediately
        response.headers["Cache-Control"] = "no-cache"
    return response


@app.get("/api/health")
def health():
    return {"status": "ok", "app": settings.APP_NAME}


@app.exception_handler(ValueError)
async def value_error(_request: Request, exc: ValueError):
    return JSONResponse({"detail": str(exc)}, status_code=400)


app.mount("/static", StaticFiles(directory=STATIC), name="static")

PAGES = {"", "login", "invite", "dashboard", "profile", "consent", "tasks", "write", "processing", "report", "admin",
         "admin-participants", "admin-participant", "admin-tasks", "admin-sessions", "admin-analytics",
         "admin-export", "admin-reports"}


@app.get("/{page}")
@app.get("/")
def page(page: str = ""):
    name = page.removesuffix(".html")
    if name not in PAGES:
        return JSONResponse({"detail": "Not found"}, status_code=404)
    return FileResponse(STATIC / "pages" / f"{name or 'index'}.html")
