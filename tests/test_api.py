"""Unit tests for the FastAPI Gold DW & live @last.fm endpoints."""

from __future__ import annotations

from unittest.mock import patch

from fastapi.testclient import TestClient

from src.api.app import app
from src.api.demo_data import get_demo_shelf_payload
from src.ingestion.lastfm_client import LastFmAPIError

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


def test_live_shelf_handles_private_profile_403() -> None:
    with patch(
        "src.api.app.fetch_live_lastfm_shelf",
        side_effect=LastFmAPIError("Private profile", code=17),
    ):
        resp = client.get("/api/live/privateuser")

    assert resp.status_code == 403
    assert "privado" in resp.json()["detail"].lower()


def test_live_shelf_handles_not_found_404() -> None:
    with patch(
        "src.api.app.fetch_live_lastfm_shelf",
        side_effect=LastFmAPIError("User not found", code=6),
    ):
        resp = client.get("/api/live/nobody_exists_xyz")

    assert resp.status_code == 404
