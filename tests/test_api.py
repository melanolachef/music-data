"""Unit tests for FastAPI Gold DW, ListenBrainz visitor, and iTunes cover resolver endpoints."""

from __future__ import annotations

from unittest.mock import patch

import httpx
import respx
from fastapi.testclient import TestClient

from src.api.app import app
from src.api.covers import ITUNES_SEARCH_URL, AlbumCoverMeta, _cover_cache, resolve_album_cover
from src.api.demo_data import get_demo_shelf_payload
from src.api.listenbrainz import LISTENBRAINZ_API_BASE, _lb_cache, fetch_listenbrainz_shelf

client = TestClient(app)


def test_health_endpoint() -> None:
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_warehouse_shelf_returns_valid_payload() -> None:
    with patch("src.api.app.fetch_gold_vinyl_shelf", return_value=get_demo_shelf_payload("all")):
        resp = client.get("/api/warehouse/shelf?period=all&limit=10")

    assert resp.status_code == 200
    data = resp.json()
    assert data["mode"] == "demo"
    assert len(data["albums"]) == 10
    assert data["albums"][0]["album_name"] == "In Rainbows"
    assert "discovery_rate_pct" in data["stats"]


def test_warehouse_shelf_rejects_invalid_period() -> None:
    resp = client.get("/api/warehouse/shelf?period=invalid")
    assert resp.status_code == 422


@respx.mock
def test_resolve_album_cover_upgrades_to_600px() -> None:
    _cover_cache.clear()
    respx.get(ITUNES_SEARCH_URL).mock(
        return_value=httpx.Response(
            200,
            json={
                "results": [
                    {
                        "artistName": "Radiohead",
                        "collectionName": "In Rainbows",
                        "artworkUrl100": "https://is1-ssl.mzstatic.com/image/thumb/100x100bb.jpg",
                        "releaseDate": "2007-10-10T07:00:00Z",
                        "primaryGenreName": "Alternative",
                    }
                ]
            },
        )
    )

    meta = resolve_album_cover("Radiohead", "In Rainbows")
    assert meta.cover_url == "https://is1-ssl.mzstatic.com/image/thumb/600x600bb.jpg"
    assert meta.release_year == 2007
    assert meta.primary_genre == "Alternative"


def test_resolve_covers_endpoint() -> None:
    fake = {
        ("Radiohead", "In Rainbows"): AlbumCoverMeta(
            cover_url="https://img/600x600bb.jpg",
            release_year=2007,
            primary_genre="Alternative",
        )
    }
    with patch("src.api.app.resolve_albums_batch", return_value=fake):
        resp = client.post(
            "/api/covers/resolve",
            json={"albums": [{"artist_name": "Radiohead", "album_name": "In Rainbows"}]},
        )

    assert resp.status_code == 200
    body = resp.json()["results"]
    assert len(body) == 1
    assert body[0]["cover_url"] == "https://img/600x600bb.jpg"
    assert body[0]["release_year"] == 2007


@respx.mock
def test_listenbrainz_shelf_builds_albums_and_handles_204_fallback() -> None:
    _lb_cache.clear()
    respx.get(f"{LISTENBRAINZ_API_BASE}/stats/user/testuser/releases").mock(
        return_value=httpx.Response(204)
    )
    respx.get(f"{LISTENBRAINZ_API_BASE}/user/testuser/listens").mock(
        return_value=httpx.Response(
            200,
            json={
                "payload": {
                    "listens": [
                        {
                            "listened_at": 1733500000,
                            "track_metadata": {
                                "artist_name": "Daft Punk",
                                "track_name": "Touch",
                                "release_name": "Random Access Memories",
                                "mbid_mapping": {
                                    "caa_release_mbid": "rel-123",
                                    "caa_id": 999,
                                },
                            },
                        },
                        {
                            "listened_at": 1733500500,
                            "track_metadata": {
                                "artist_name": "Daft Punk",
                                "track_name": "Instant Crush",
                                "release_name": "Random Access Memories",
                                "mbid_mapping": {},
                            },
                        },
                    ]
                }
            },
        )
    )

    with patch("src.api.listenbrainz.resolve_albums_batch", return_value={}):
        result = fetch_listenbrainz_shelf("testuser", period="all")

    assert result["mode"] == "listenbrainz"
    assert result["username"] == "testuser"
    assert len(result["albums"]) == 1
    assert result["albums"][0]["album_name"] == "Random Access Memories"
    assert (
        result["albums"][0]["cover_url"]
        == "https://coverartarchive.org/release/rel-123/999-500.jpg"
    )
    assert len(result["albums"][0]["tracks"]) == 2


@respx.mock
def test_listenbrainz_endpoint_returns_404_for_missing_user() -> None:
    _lb_cache.clear()
    respx.get(f"{LISTENBRAINZ_API_BASE}/stats/user/nobody_xyz_404/releases").mock(
        return_value=httpx.Response(404)
    )

    resp = client.get("/api/listenbrainz/nobody_xyz_404")
    assert resp.status_code == 404
