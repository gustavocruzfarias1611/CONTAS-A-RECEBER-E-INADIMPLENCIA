from __future__ import annotations

import base64
import hmac
import os
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .db import DatabaseError, SiengeDatabase

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env", encoding="utf-8-sig", override=True)

app = FastAPI(
    title="Dashboard Financeiro Sienge",
    version="2.0.0",
    docs_url="/api/docs",
    redoc_url=None,
)
db = SiengeDatabase()


@app.middleware("http")
async def protect_and_harden(request: Request, call_next):
    app_user = os.getenv("APP_USERNAME", "").strip()
    app_password = os.getenv("APP_PASSWORD", "")
    if app_user and app_password:
        authorization = request.headers.get("Authorization", "")
        valid = False
        if authorization.startswith("Basic "):
            try:
                decoded = base64.b64decode(authorization[6:]).decode("utf-8")
                username, password = decoded.split(":", 1)
                valid = hmac.compare_digest(username, app_user) and hmac.compare_digest(password, app_password)
            except (ValueError, UnicodeDecodeError):
                valid = False
        if not valid:
            return JSONResponse(
                status_code=401,
                content={"detail": "Autenticação necessária."},
                headers={"WWW-Authenticate": 'Basic realm="Dashboard Sienge"'},
            )
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store" if request.url.path.startswith("/api/") else "private, max-age=300"
    response.headers["Content-Security-Policy"] = "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'"
    return response


@app.get("/api/health")
def health() -> dict:
    try:
        return db.health()
    except DatabaseError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/api/schema/discovery")
def schema_discovery() -> dict:
    try:
        return db.schema_report()
    except DatabaseError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/api/dashboard/data")
def dashboard_data(refresh: bool = False) -> dict:
    try:
        return db.dashboard_data(force=refresh)
    except DatabaseError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post("/api/dashboard/refresh")
def refresh_dashboard() -> dict:
    db.clear_cache()
    try:
        return db.dashboard_data(force=True)
    except DatabaseError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/api/security")
def security_status() -> dict:
    return {
        "databaseCredentialsInFrontend": False,
        "databaseSessionReadOnly": True,
        "sameOriginFrontend": True,
        "sourceSqlOverrideEnabled": (ROOT / os.getenv("SOURCE_SQL_FILE", "config/source.sql")).exists(),
    }


FRONTEND = ROOT / "frontend"
app.mount("/assets", StaticFiles(directory=FRONTEND), name="assets")


@app.get("/")
def index() -> FileResponse:
    return FileResponse(FRONTEND / "index.html")


@app.get("/{path:path}")
def frontend_file(path: str) -> FileResponse:
    candidate = (FRONTEND / path).resolve()
    if FRONTEND.resolve() not in candidate.parents or not candidate.exists() or not candidate.is_file():
        return FileResponse(FRONTEND / "index.html")
    return FileResponse(candidate)
