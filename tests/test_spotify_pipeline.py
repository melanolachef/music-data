"""Unit tests for Spotify OAuth client, recently-played ingestion, and history JSON importer."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import httpx
import respx

from src.db.postgres import RunMetrics
from src.ingestion.spotify_client import (
    SPOTIFY_API_BASE_URL,
    SPOTIFY_TOKEN_URL,
    SpotifyClient,
)
from src.ingestion.spotify_history import (
    extract_track_id_from_uri,
    parse_extended_history_entry,
    run_spotify_history_import,
)
from src.ingestion.spotify_plays import (
    compute_play_hash,
    extract_best_image_url,
    parse_iso_timestamp_to_utc,
    parse_recently_played_item,
    run_spotify_recently_played_ingestion,
)


def _sample_spotify_track(
    *,
    track_id: str = "4VqPOruhp5EdPBeR92t6lQ",
    name: str = "Uprising",
    artist_id: str = "12Chz98pHFMPJEknJQMWvI",
    artist_name: str = "Muse",
    album_id: str = "alb_resistance",
    album_name: str = "The Resistance",
    release_date: str = "2009-09-10",
    duration_ms: int = 304840,
    popularity: int = 79,
) -> dict[str, Any]:
    return {
        "id": track_id,
        "name": name,
        "artists": [{"id": artist_id, "name": artist_name}],
        "album": {
            "id": album_id,
            "name": album_name,
            "album_type": "album",
            "release_date": release_date,
            "release_date_precision": "day",
            "images": [
                {"url": "https://i.scdn.co/image/64", "width": 64, "height": 64},
                {"url": "https://i.scdn.co/image/640", "width": 640, "height": 640},
                {"url": "https://i.scdn.co/image/300", "width": 300, "height": 300},
            ],
        },
        "duration_ms": duration_ms,
        "popularity": popularity,
        "explicit": False,
        "track_number": 1,
        "disc_number": 1,
        "external_ids": {"isrc": "GBAHT0900320"},
    }


def _sample_recently_played_item(
    played_at: str = "2026-12-07T14:22:10.500Z",
    **track_kwargs: Any,
) -> dict[str, Any]:
    return {
        "played_at": played_at,
        "context": {"type": "album", "uri": "spotify:album:alb_resistance"},
        "track": _sample_spotify_track(**track_kwargs),
    }


class TestParsingAndHashing:
    def test_play_hash_is_deterministic(self) -> None:
        h1 = compute_play_hash("Lucas", 1733581330500, "4VqPOruhp5EdPBeR92t6lQ")
        h2 = compute_play_hash(" lucas ", 1733581330500, "4VqPOruhp5EdPBeR92t6lQ ")
        h3 = compute_play_hash("lucas", 1733581330501, "4VqPOruhp5EdPBeR92t6lQ")
        assert h1 == h2
        assert len(h1) == 64
        assert h1 != h3

    def test_parse_iso_timestamp_to_utc(self) -> None:
        dt, ms = parse_iso_timestamp_to_utc("2026-12-07T14:22:10.500Z")
        assert dt.year == 2026
        assert ms == int(dt.timestamp() * 1000)

    def test_extract_best_image_url(self) -> None:
        url = extract_best_image_url(
            [
                {"url": "https://img/64", "width": 64},
                {"url": "https://img/640", "width": 640},
                {"url": "https://img/300", "width": 300},
            ]
        )
        assert url == "https://img/640"
        assert extract_best_image_url(None) is None

    def test_parse_recently_played_item(self) -> None:
        parsed = parse_recently_played_item(_sample_recently_played_item(), "lucas_sp")
        assert parsed is not None
        play, track = parsed
        assert play.spotify_user_id == "lucas_sp"
        assert play.spotify_track_id == "4VqPOruhp5EdPBeR92t6lQ"
        assert play.context_type == "album"
        assert play.source == "recently_played_api"
        assert track.album_image_url == "https://i.scdn.co/image/640"
        assert track.isrc == "GBAHT0900320"


class TestExtendedHistoryImporter:
    def test_extract_track_id_from_uri(self) -> None:
        assert extract_track_id_from_uri("spotify:track:abc123") == "abc123"
        assert extract_track_id_from_uri("spotify:episode:ep999") is None
        assert extract_track_id_from_uri(None) is None

    def test_skips_short_plays_and_podcasts(self) -> None:
        short_play = {
            "ts": "2025-05-01T12:00:00Z",
            "ms_played": 12000,
            "spotify_track_uri": "spotify:track:t1",
        }
        podcast = {
            "ts": "2025-05-01T12:05:00Z",
            "ms_played": 1800000,
            "spotify_track_uri": None,
            "spotify_episode_uri": "spotify:episode:ep1",
        }
        valid = {
            "ts": "2025-05-01T12:10:00Z",
            "ms_played": 215000,
            "spotify_track_uri": "spotify:track:t2",
            "reason_start": "clickrow",
        }

        assert parse_extended_history_entry(short_play, "lucas") is None
        assert parse_extended_history_entry(podcast, "lucas") is None
        rec = parse_extended_history_entry(valid, "lucas")
        assert rec is not None
        assert rec.spotify_track_id == "t2"
        assert rec.ms_played == 215000
        assert rec.source == "extended_history_json"

    def test_run_history_import_from_json_file(self, tmp_path: Path) -> None:
        sample_file = tmp_path / "Streaming_History_Audio_2025.json"
        sample_file.write_text(
            json.dumps(
                [
                    {
                        "ts": "2025-01-10T20:00:00Z",
                        "ms_played": 200000,
                        "spotify_track_uri": "spotify:track:trackA",
                    },
                    {
                        "ts": "2025-01-10T20:04:00Z",
                        "ms_played": 5000,
                        "spotify_track_uri": "spotify:track:skipped",
                    },
                ]
            ),
            encoding="utf-8",
        )

        fake_conn = MagicMock()
        fake_tracker = MagicMock()
        fake_tracker.__enter__.return_value = RunMetrics()
        fake_tracker.__exit__.return_value = False

        with (
            patch("src.ingestion.spotify_history.track_pipeline_run", return_value=fake_tracker),
            patch("src.ingestion.spotify_history.upsert_spotify_plays", return_value=1),
        ):
            summary = run_spotify_history_import(
                fake_conn,
                [sample_file],
                spotify_user_id="lucas",
            )

        assert summary.files_processed == 1
        assert summary.records_extracted == 1
        assert summary.records_loaded == 1
        assert summary.skipped_non_music_or_short == 1


class TestSpotifyClientAndIncrementalPipeline:
    @respx.mock
    def test_refresh_token_oauth_and_401_recovery(self) -> None:
        token_route = respx.post(SPOTIFY_TOKEN_URL).mock(
            side_effect=[
                httpx.Response(200, json={"access_token": "tok-1", "expires_in": 3600}),
                httpx.Response(200, json={"access_token": "tok-2", "expires_in": 3600}),
            ]
        )
        me_route = respx.get(f"{SPOTIFY_API_BASE_URL}/me").mock(
            side_effect=[
                httpx.Response(401, json={"error": {"status": 401}}),
                httpx.Response(200, json={"id": "lucas_sp", "display_name": "Lucas"}),
            ]
        )

        with SpotifyClient("cid", "csecret", refresh_token="ref-1", rate_limit_rps=0) as client:
            profile = client.get_current_user()

        assert profile["id"] == "lucas_sp"
        assert token_route.call_count == 2
        assert me_route.call_count == 2

    @respx.mock
    def test_retries_429_and_batches_tracks_and_artists_by_50(self) -> None:
        respx.post(SPOTIFY_TOKEN_URL).mock(
            return_value=httpx.Response(200, json={"access_token": "tok", "expires_in": 3600})
        )
        tracks_route = respx.get(f"{SPOTIFY_API_BASE_URL}/tracks").mock(
            side_effect=[
                httpx.Response(429, headers={"Retry-After": "0"}),
                httpx.Response(
                    200,
                    json={"tracks": [_sample_spotify_track(track_id=f"t{i}") for i in range(50)]},
                ),
                httpx.Response(
                    200,
                    json={
                        "tracks": [_sample_spotify_track(track_id=f"t{i}") for i in range(50, 60)]
                    },
                ),
            ]
        )

        with SpotifyClient("cid", "csecret", rate_limit_rps=0) as client:
            tracks = client.get_tracks_batch([f"t{i}" for i in range(60)])

        assert tracks_route.call_count == 3  # 1x 429 retry + 50 + 10
        assert len(tracks) == 60

    @respx.mock
    def test_falls_back_to_single_artist_endpoint_on_403(self) -> None:
        respx.post(SPOTIFY_TOKEN_URL).mock(
            return_value=httpx.Response(200, json={"access_token": "tok", "expires_in": 3600})
        )
        respx.get(f"{SPOTIFY_API_BASE_URL}/artists").mock(
            return_value=httpx.Response(
                403, json={"error": {"status": 403, "message": "Forbidden"}}
            )
        )
        respx.get(f"{SPOTIFY_API_BASE_URL}/artists/a1").mock(
            return_value=httpx.Response(
                200, json={"id": "a1", "name": "Arlindo Cruz", "images": []}
            )
        )
        respx.get(f"{SPOTIFY_API_BASE_URL}/artists/a2").mock(
            return_value=httpx.Response(
                200, json={"id": "a2", "name": "Jorge Ben Jor", "images": []}
            )
        )

        with SpotifyClient("cid", "csecret", rate_limit_rps=0) as client:
            artists = client.get_artists_batch(["a1", "a2"])

        assert [a["name"] for a in artists] == ["Arlindo Cruz", "Jorge Ben Jor"]

    @respx.mock
    def test_incremental_recently_played_uses_watermark_overlap(self) -> None:
        respx.post(SPOTIFY_TOKEN_URL).mock(
            return_value=httpx.Response(200, json={"access_token": "tok", "expires_in": 3600})
        )
        respx.get(f"{SPOTIFY_API_BASE_URL}/me").mock(
            return_value=httpx.Response(200, json={"id": "lucas_sp"})
        )

        captured_after: list[str | None] = []

        def _rp_responder(request: httpx.Request) -> httpx.Response:
            captured_after.append(request.url.params.get("after"))
            return httpx.Response(200, json={"items": [_sample_recently_played_item()]})

        respx.get(f"{SPOTIFY_API_BASE_URL}/me/player/recently-played").mock(
            side_effect=_rp_responder
        )

        fake_conn = MagicMock()
        fake_tracker = MagicMock()
        fake_tracker.__enter__.return_value = RunMetrics()
        fake_tracker.__exit__.return_value = False

        with (
            patch(
                "src.ingestion.spotify_plays.get_last_play_watermark",
                return_value=1733580060000,
            ),
            patch("src.ingestion.spotify_plays.track_pipeline_run", return_value=fake_tracker),
            patch("src.ingestion.spotify_plays.upsert_spotify_tracks", return_value=1),
            patch("src.ingestion.spotify_plays.upsert_spotify_plays", return_value=1),
            patch("src.ingestion.spotify_plays.get_tracks_pending_enrichment", return_value=[]),
            patch("src.ingestion.spotify_plays.get_artists_pending_enrichment", return_value=[]),
            SpotifyClient("cid", "csecret", refresh_token="ref", rate_limit_rps=0) as client,
        ):
            summary = run_spotify_recently_played_ingestion(
                fake_conn,
                client,
                overlap_ms=60_000,
            )

        assert captured_after == ["1733580000000"]
        assert summary.plays_extracted == 1
        assert summary.plays_loaded == 1
        assert summary.tracks_upserted == 1
