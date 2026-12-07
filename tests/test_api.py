"""Unit tests for the FastAPI Gold Data Warehouse endpoints."""

from __future__ import annotations

from unittest.mock import patch

from fastapi.testclient import TestClient

from src.api.app import app
from src.api.demo_data import get_demo_shelf_payload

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
