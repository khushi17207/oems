"""Health check: a real round trip to MySQL."""

from __future__ import annotations

import time

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.config import get_settings
from app.core.errors import mysql_error_parts
from app.db.engines import app_engine

router = APIRouter(prefix="/api", tags=["system"])


@router.get("/health")
def health():
    """Liveness + a real round trip to MySQL. 503 when the database is unreachable."""
    started = time.perf_counter()
    try:
        with app_engine().connect() as conn:
            version = conn.execute(text("SELECT VERSION()")).scalar()
        db = {"status": "up", "version": version}
    except DBAPIError as exc:
        errno, message = mysql_error_parts(exc)
        db = {"status": "down", "error": {"code": errno, "message": message}}
    db["latency_ms"] = round((time.perf_counter() - started) * 1000, 3)
    body = {"status": "ok" if db["status"] == "up" else "degraded", "api": "up", "database": db,
            "environment": get_settings().app_env}
    return JSONResponse(body, status_code=200 if db["status"] == "up" else 503)
