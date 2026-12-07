"""FastAPI application exposing the Spotify Music Habits Data Warehouse to the 3D Vinyl Room."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from src.api.service import fetch_gold_vinyl_shelf
from src.config.logging import configure_logging
from src.config.settings import PROJECT_ROOT, get_settings

settings = get_settings()
configure_logging(log_level=settings.log_level, log_format=settings.log_format)

app = FastAPI(
    title="Music Habits Data Warehouse API",
    description=(
        "API analítica da camada Gold (Star Schema 100% Spotify) para a Estante de Vinis 3D."
    ),
    version="2.0.0",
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


# Optionally serve built frontend bundle when running as a unified container/service
WEB_DIST_DIR: Path = PROJECT_ROOT / "web" / "dist"
if WEB_DIST_DIR.exists():
    app.mount("/", StaticFiles(directory=str(WEB_DIST_DIR), html=True), name="frontend")
