"""Unit tests for Last.fm client, parsing, hashing, and chronological pagination."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from unittest.mock import MagicMock, patch

import httpx
import pytest
import respx

from src.db.postgres import RunMetrics
from src.ingestion.lastfm_client import (
    LASTFM_BASE_URL,
    LastFmAPIError,
    LastFmClient,
)
from src.ingestion.lastfm_scrobbles import (
    compute_scrobble_hash,
    parse_scrobble,
    run_lastfm_scrobbles_ingestion,
)
from src.ingestion.lastfm_tags import compute_entity_key


def _sample_raw_track(
    *,
    name: str = "Paranoid Android",
    artist: str = "Radiohead",
    album: str = "OK Computer",
    uts: str = "1700000000",
    nowplaying: bool = False,
) -> dict[str, Any]:
    track: dict[str, Any] = {
        "name": name,
        "mbid": "",
        "url": "https://www.last.fm/music/Radiohead/_/Paranoid+Android",
        "artist": {"#text": artist, "mbid": "a74b1b7f-71a5-4011-9441-d0b5e4122711"},
        "album": {"#text": album, "mbid": ""},
    }
    if nowplaying:
        track["@attr"] = {"nowplaying": "true"}
    else:
        track["date"] = {"uts": uts, "#text": "14 Nov 2023, 22:13"}
    return track


class TestHashingAndParsing:
    def test_scrobble_hash_is_deterministic_and_case_insensitive(self) -> None:
        h1 = compute_scrobble_hash("Lucas", 1700000000, "Radiohead", "Paranoid Android")
        h2 = compute_scrobble_hash(" lucas ", 1700000000, "radiohead ", " paranoid android")
        h3 = compute_scrobble_hash("lucas", 1700000001, "Radiohead", "Paranoid Android")

        assert h1 == h2
        assert len(h1) == 64
        assert h1 != h3

    def test_entity_key_distinguishes_artist_and_track(self) -> None:
        artist_key = compute_entity_key("artist", "Daft Punk")
        track_key = compute_entity_key("track", "Daft Punk", "Around the World")
        assert artist_key != track_key
        assert len(artist_key) == 64

    def test_parse_scrobble_valid_track(self) -> None:
        raw = _sample_raw_track()
        record = parse_scrobble(raw, "lucas")

        assert record is not None
        assert record.lastfm_username == "lucas"
        assert record.played_at_uts == 1700000000
        assert record.played_at_utc == datetime.fromtimestamp(1700000000, tz=UTC)
        assert record.track_name == "Paranoid Android"
        assert record.artist_name == "Radiohead"
        assert record.album_name == "OK Computer"
        assert record.track_mbid is None
        assert record.artist_mbid == "a74b1b7f-71a5-4011-9441-d0b5e4122711"
        assert record.raw_payload == raw

    def test_parse_scrobble_skips_now_playing(self) -> None:
        raw = _sample_raw_track(nowplaying=True)
        assert parse_scrobble(raw, "lucas") is None

    def test_parse_scrobble_skips_missing_timestamp(self) -> None:
        raw = _sample_raw_track()
        del raw["date"]
        assert parse_scrobble(raw, "lucas") is None


class TestLastFmClient:
    @respx.mock
    def test_get_recent_tracks_normalizes_single_dict_response(self) -> None:
        respx.get(LASTFM_BASE_URL).mock(
            return_value=httpx.Response(
                200,
                json={
                    "recenttracks": {
                        "track": _sample_raw_track(),
                        "@attr": {"page": "1", "totalPages": "1", "total": "1"},
                    }
                },
            )
        )

        with LastFmClient(api_key="test-key", rate_limit_rps=0) as client:
            page = client.get_recent_tracks_page("lucas", page=1)

        assert len(page.tracks) == 1
        assert page.total_pages == 1
        assert page.total_tracks == 1

    @respx.mock
    def test_retries_on_transient_lastfm_error_29(self) -> None:
        route = respx.get(LASTFM_BASE_URL).mock(
            side_effect=[
                httpx.Response(200, json={"error": 29, "message": "Rate limit exceeded"}),
                httpx.Response(
                    200,
                    json={
                        "recenttracks": {
                            "track": [_sample_raw_track()],
                            "@attr": {"page": "1", "totalPages": "1", "total": "1"},
                        }
                    },
                ),
            ]
        )

        with LastFmClient(api_key="test-key", rate_limit_rps=0) as client:
            page = client.get_recent_tracks_page("lucas", page=1)

        assert route.call_count == 2
        assert len(page.tracks) == 1

    @respx.mock
    def test_raises_immediately_on_permanent_api_error(self) -> None:
        route = respx.get(LASTFM_BASE_URL).mock(
            return_value=httpx.Response(200, json={"error": 10, "message": "Invalid API key"})
        )

        with (
            LastFmClient(api_key="bad-key", rate_limit_rps=0) as client,
            pytest.raises(LastFmAPIError) as exc_info,
        ):
            client.get_recent_tracks_page("lucas", page=1)

        assert exc_info.value.code == 10
        assert route.call_count == 1

    @respx.mock
    def test_get_artist_top_tags_handles_artist_not_found(self) -> None:
        respx.get(LASTFM_BASE_URL).mock(
            return_value=httpx.Response(200, json={"error": 6, "message": "Artist not found"})
        )

        with LastFmClient(api_key="test-key", rate_limit_rps=0) as client:
            tags, raw = client.get_artist_top_tags("Unknown Indie Band")

        assert tags == []
        assert raw["error"] == 6


class TestIncrementalPipeline:
    @respx.mock
    def test_persists_multipage_backfill_oldest_to_newest_with_watermark_overlap(self) -> None:
        """Verify page 1 discovers totalPages=3, then pages load in order 3 -> 2 -> 1."""
        pages_payload = {
            "1": {
                "recenttracks": {
                    "track": [
                        _sample_raw_track(name="Now Playing", nowplaying=True),
                        _sample_raw_track(name="Track Newest", uts="1700000300"),
                    ],
                    "@attr": {"page": "1", "totalPages": "3", "total": "3"},
                }
            },
            "2": {
                "recenttracks": {
                    "track": [_sample_raw_track(name="Track Middle", uts="1700000200")],
                    "@attr": {"page": "2", "totalPages": "3", "total": "3"},
                }
            },
            "3": {
                "recenttracks": {
                    "track": [_sample_raw_track(name="Track Oldest", uts="1700000100")],
                    "@attr": {"page": "3", "totalPages": "3", "total": "3"},
                }
            },
        }

        requested_from_params: list[str | None] = []

        def _responder(request: httpx.Request) -> httpx.Response:
            requested_from_params.append(request.url.params.get("from"))
            page_num = request.url.params["page"]
            return httpx.Response(200, json=pages_payload[page_num])

        respx.get(LASTFM_BASE_URL).mock(side_effect=_responder)

        persisted_track_order: list[str] = []

        def _fake_upsert(_conn: Any, records: list[Any]) -> int:
            persisted_track_order.extend(r.track_name for r in records)
            return len(records)

        fake_conn = MagicMock()
        fake_tracker = MagicMock()
        fake_tracker.__enter__.return_value = RunMetrics()
        fake_tracker.__exit__.return_value = False

        with (
            patch(
                "src.ingestion.lastfm_scrobbles.get_last_scrobble_watermark",
                return_value=1700000060,
            ),
            patch("src.ingestion.lastfm_scrobbles.track_pipeline_run", return_value=fake_tracker),
            patch(
                "src.ingestion.lastfm_scrobbles.upsert_lastfm_scrobbles", side_effect=_fake_upsert
            ),
            LastFmClient(api_key="test-key", rate_limit_rps=0) as client,
        ):
            summary = run_lastfm_scrobbles_ingestion(
                conn=fake_conn,
                client=client,
                username="lucas",
                overlap_seconds=60,
            )

        # Watermark 1700000060 - 60s overlap = 1700000000
        assert all(p == "1700000000" for p in requested_from_params)
        # Persisted strictly oldest -> newest for crash-safe watermark progression
        assert persisted_track_order == ["Track Oldest", "Track Middle", "Track Newest"]
        assert summary.pages_fetched == 3
        assert summary.records_extracted == 3
        assert summary.records_loaded == 3
        assert summary.now_playing_skipped == 1
        assert summary.watermark_from == 1700000000
        assert summary.watermark_to == 1700000300
