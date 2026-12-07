"""FastAPI application exposing the Spotify Music Habits Data Warehouse to the 3D Vinyl Room."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from src.api.covers import resolve_albums_batch
from src.api.listenbrainz import ListenBrainzError, fetch_listenbrainz_shelf
from src.api.service import fetch_gold_vinyl_shelf
from src.config.logging import configure_logging
from src.config.settings import PROJECT_ROOT, get_settings

settings = get_settings()
configure_logging(log_level=settings.log_level, log_format=settings.log_format)

app = FastAPI(
    title="Music Habits Data Warehouse API",
    description=(
        "API analítica da camada Gold (Star Schema 100% Spotify), modo visitante público "
        "via ListenBrainz e resolvedor de capas para a Estante de Vinis 3D."
    ),
    version="2.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


class AlbumCoverQuery(BaseModel):
    artist_name: str = Field(min_length=1, max_length=200)
    album_name: str = Field(min_length=1, max_length=200)


class CoverResolveRequest(BaseModel):
    albums: list[AlbumCoverQuery] = Field(min_length=1, max_length=24)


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


@app.get("/api/listenbrainz/{username}")
def get_listenbrainz_shelf(
    username: str,
    period: str = Query(default="all", pattern="^(7d|30d|90d|365d|all)$"),
    limit: int = Query(default=16, ge=4, le=24),
) -> dict[str, Any]:
    """Fetch a live 3D vinyl shelf for any public ListenBrainz @username (free, no key)."""
    try:
        return fetch_listenbrainz_shelf(username, period=period, limit=limit)
    except ListenBrainzError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@app.post("/api/covers/resolve")
def resolve_covers(body: CoverResolveRequest) -> dict[str, list[dict[str, Any]]]:
    """Resolve public 600x600 album covers, years, and genres for client-side JSON uploads."""
    pairs = [(item.artist_name, item.album_name) for item in body.albums]
    resolved = resolve_albums_batch(pairs)
    return {
        "results": [
            {
                "artist_name": item.artist_name,
                "album_name": item.album_name,
                "cover_url": resolved[
                    (item.artist_name.strip(), item.album_name.strip())
                ].cover_url,
                "release_year": resolved[
                    (item.artist_name.strip(), item.album_name.strip())
                ].release_year,
                "primary_genre": resolved[
                    (item.artist_name.strip(), item.album_name.strip())
                ].primary_genre,
            }
            for item in body.albums
        ]
    }


# Optionally serve built frontend bundle when running as a unified container/service
WEB_DIST_DIR: Path = PROJECT_ROOT / "web" / "dist"
if WEB_DIST_DIR.exists():
    app.mount("/", StaticFiles(directory=str(WEB_DIST_DIR), html=True), name="frontend")
