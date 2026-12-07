"""FastAPI application exposing the Music Habits Data Warehouse & live @last.fm Vinyl Room."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from src.api.service import fetch_gold_vinyl_shelf, fetch_live_lastfm_shelf
from src.config.logging import configure_logging
from src.config.settings import PROJECT_ROOT, get_settings
from src.ingestion.lastfm_client import LastFmAPIError

settings = get_settings()
configure_logging(log_level=settings.log_level, log_format=settings.log_format)

app = FastAPI(
    title="Music Habits Data Warehouse API",
    description=(
        "API analítica da camada Gold (Star Schema) e modo visitante @last.fm "
        "para a Estante de Vinis 3D."
    ),
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health() -> dict[str, str]:
    """Liveness check endpoint."""
    return {"status": "ok", "service": "music-data-dw"}


@app.get("/api/warehouse/shelf")
def get_warehouse_shelf(
    period: str = Query(default="all", pattern="^(7d|30d|90d|365d|all)$"),
    limit: int = Query(default=16, ge=4, le=30),
) -> dict[str, Any]:
    """Return top albums & DW analytics from the Gold Star Schema (with demo fallback)."""
    return fetch_gold_vinyl_shelf(get_settings(), period=period, limit=limit)


@app.get("/api/live/{username}")
def get_live_shelf(
    username: str,
    period: str = Query(default="3month", pattern="^(7day|1month|3month|6month|12month|overall)$"),
    limit: int = Query(default=14, ge=4, le=24),
) -> dict[str, Any]:
    """Fetch a live vinyl shelf for any public Last.fm username."""
    try:
        return fetch_live_lastfm_shelf(get_settings(), username, period=period, limit=limit)
    except ValueError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except LastFmAPIError as exc:
        if exc.code == 17:
            raise HTTPException(
                status_code=403,
                detail=f"O perfil @{username} está configurado como privado no Last.fm.",
            ) from exc
        if exc.code == 6:
            raise HTTPException(
                status_code=404,
                detail=f"Usuário @{username} não encontrado ou sem scrobbles neste período.",
            ) from exc
        raise HTTPException(status_code=502, detail=str(exc)) from exc


# Optionally serve built frontend bundle when running as a unified container/service
WEB_DIST_DIR: Path = PROJECT_ROOT / "web" / "dist"
if WEB_DIST_DIR.exists():
    app.mount("/", StaticFiles(directory=str(WEB_DIST_DIR), html=True), name="frontend")
