"""Unit tests for Spotify normalization, matching engine, OAuth client, and enrichment."""

from __future__ import annotations

from typing import Any

import httpx
import pytest
import respx

from src.db.postgres import PendingTrack
from src.ingestion.spotify_client import (
    SPOTIFY_API_BASE_URL,
    SPOTIFY_TOKEN_URL,
    SpotifyClient,
)
from src.ingestion.spotify_enrichment import (
    enrich_single_track,
    extract_best_image_url,
)
from src.ingestion.spotify_matcher import (
    clean_artist_name,
    clean_track_title,
    compute_lastfm_track_key,
    select_best_match,
    strip_accents,
)


def _spotify_track(
    *,
    track_id: str = "track123",
    name: str = "Bohemian Rhapsody",
    artists: list[tuple[str, str]] | None = None,
    album_id: str = "alb123",
    album_name: str = "A Night at the Opera",
    release_date: str = "1975-11-21",
    duration_ms: int = 354320,
    popularity: int = 85,
    explicit: bool = False,
    isrc: str = "GBUM71029604",
    images: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    artist_list = artists or [("art123", "Queen")]
    return {
        "id": track_id,
        "name": name,
        "artists": [{"id": aid, "name": aname} for aid, aname in artist_list],
        "album": {
            "id": album_id,
            "name": album_name,
            "release_date": release_date,
            "release_date_precision": "day",
            "images": images
            if images is not None
            else [
                {"url": "https://i.scdn.co/image/small64", "width": 64, "height": 64},
                {"url": "https://i.scdn.co/image/large640", "width": 640, "height": 640},
                {"url": "https://i.scdn.co/image/med300", "width": 300, "height": 300},
            ],
        },
        "duration_ms": duration_ms,
        "popularity": popularity,
        "explicit": explicit,
        "external_ids": {"isrc": isrc},
    }


class TestNormalization:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("Bohemian Rhapsody - Remastered 2011", "bohemian rhapsody"),
            ("Bohemian Rhapsody (2011 Remaster)", "bohemian rhapsody"),
            ("SICKO MODE (feat. Drake)", "sicko mode"),
            ("Águas de Março (Deluxe Edition)", "aguas de marco"),
            ("Take On Me - Radio Edit", "take on me"),
            ("Come Together [Bonus Track]", "come together"),
            ("Remastered", "remastered"),  # Fallback guard when title is literally "Remastered"
        ],
    )
    def test_clean_track_title(self, raw: str, expected: str) -> None:
        assert clean_track_title(raw) == expected

    def test_clean_artist_name_strips_feat_and_accents(self) -> None:
        assert clean_artist_name("Elis Regina & Tom Jobim") == "elis regina and tom jobim"
        assert clean_artist_name("Travis Scott feat. Drake") == "travis scott"
        assert strip_accents("Beyoncé") == "Beyonce"

    def test_lastfm_track_key_is_deterministic(self) -> None:
        k1 = compute_lastfm_track_key("Radiohead", "Paranoid Android")
        k2 = compute_lastfm_track_key("  radiohead ", "paranoid   android")
        assert k1 == k2
        assert len(k1) == 64


class TestMatchingEngine:
    def test_exact_match(self) -> None:
        candidates = [_spotify_track(name="Bohemian Rhapsody")]
        result = select_best_match("Queen", "Bohemian Rhapsody", "A Night at the Opera", candidates)

        assert result.match_status == "matched"
        assert result.match_method == "exact"
        assert result.match_score == 100.0

    def test_normalized_match_handles_remaster_and_accents(self) -> None:
        candidates = [
            _spotify_track(
                track_id="t_remaster",
                name="Bohemian Rhapsody - Remastered 2011",
                artists=[("a1", "Queen")],
                album_name="A Night At The Opera (2011 Remaster)",
            )
        ]
        result = select_best_match("Queen", "Bohemian Rhapsody", "A Night at the Opera", candidates)

        assert result.match_status == "matched"
        assert result.match_method == "normalized"
        assert result.match_score >= 95.0

    def test_matches_secondary_credited_artist(self) -> None:
        candidates = [
            _spotify_track(
                name="Águas de Março",
                artists=[("a1", "Antônio Carlos Jobim"), ("a2", "Elis Regina")],
                album_name="Elis & Tom",
            )
        ]
        result = select_best_match("Elis Regina", "Aguas de Marco", "Elis & Tom", candidates)

        assert result.match_status == "matched"
        assert result.match_score >= 95.0

    def test_album_bonus_prefers_studio_album_over_compilation(self) -> None:
        compilation = _spotify_track(
            track_id="comp_id",
            name="Bohemian Rhapsody",
            album_name="Greatest Hits",
            popularity=90,
        )
        studio = _spotify_track(
            track_id="studio_id",
            name="Bohemian Rhapsody",
            album_name="A Night at the Opera",
            popularity=80,
        )
        result = select_best_match(
            "Queen",
            "Bohemian Rhapsody",
            "A Night at the Opera",
            [compilation, studio],
        )

        assert result.match_status == "matched"
        assert result.candidate is not None
        assert result.candidate["id"] == "studio_id"

    def test_rejects_wrong_artist_with_same_title(self) -> None:
        wrong_artist = _spotify_track(
            name="Creep",
            artists=[("a_tlc", "TLC")],
            album_name="CrazySexyCool",
        )
        result = select_best_match("Radiohead", "Creep", "Pablo Honey", [wrong_artist])

        assert result.match_status == "low_confidence"

    def test_empty_candidates_returns_not_found(self) -> None:
        result = select_best_match("Obscure Band", "Unreleased Demo", None, [])
        assert result.match_status == "not_found"
        assert result.candidate is None


class TestSpotifyClientAndEnrichment:
    def test_extract_best_image_url_picks_highest_resolution(self) -> None:
        url = extract_best_image_url(
            [
                {"url": "https://img/64", "width": 64},
                {"url": "https://img/640", "width": 640},
                {"url": "https://img/300", "width": 300},
            ]
        )
        assert url == "https://img/640"
        assert extract_best_image_url([]) is None

    @respx.mock
    def test_oauth_token_cached_across_requests_and_refreshed_on_401(self) -> None:
        token_route = respx.post(SPOTIFY_TOKEN_URL).mock(
            side_effect=[
                httpx.Response(200, json={"access_token": "tok-1", "expires_in": 3600}),
                httpx.Response(200, json={"access_token": "tok-2", "expires_in": 3600}),
            ]
        )
        search_route = respx.get(f"{SPOTIFY_API_BASE_URL}/search").mock(
            side_effect=[
                httpx.Response(200, json={"tracks": {"items": [_spotify_track()]}}),
                httpx.Response(401, json={"error": {"status": 401, "message": "Expired"}}),
                httpx.Response(200, json={"tracks": {"items": [_spotify_track()]}}),
            ]
        )

        with SpotifyClient("cid", "csecret", rate_limit_rps=0) as client:
            first = client.search_tracks("queen bohemian")
            second = client.search_tracks("queen bohemian")

        assert len(first) == 1
        assert len(second) == 1
        assert token_route.call_count == 2
        assert search_route.call_count == 3

    @respx.mock
    def test_retries_on_429_respecting_retry_after(self) -> None:
        respx.post(SPOTIFY_TOKEN_URL).mock(
            return_value=httpx.Response(200, json={"access_token": "tok", "expires_in": 3600})
        )
        route = respx.get(f"{SPOTIFY_API_BASE_URL}/search").mock(
            side_effect=[
                httpx.Response(429, headers={"Retry-After": "0"}),
                httpx.Response(200, json={"tracks": {"items": [_spotify_track()]}}),
            ]
        )

        with SpotifyClient("cid", "csecret", rate_limit_rps=0) as client:
            items = client.search_tracks("queen")

        assert route.call_count == 2
        assert len(items) == 1

    @respx.mock
    def test_get_artists_batch_chunks_by_50(self) -> None:
        respx.post(SPOTIFY_TOKEN_URL).mock(
            return_value=httpx.Response(200, json={"access_token": "tok", "expires_in": 3600})
        )

        def _artists_responder(request: httpx.Request) -> httpx.Response:
            ids = request.url.params["ids"].split(",")
            return httpx.Response(
                200,
                json={"artists": [{"id": aid, "name": f"Artist {aid}"} for aid in ids]},
            )

        route = respx.get(f"{SPOTIFY_API_BASE_URL}/artists").mock(side_effect=_artists_responder)

        with SpotifyClient("cid", "csecret", rate_limit_rps=0) as client:
            artists = client.get_artists_batch([f"id_{i}" for i in range(60)])

        assert route.call_count == 2  # 50 + 10
        assert len(artists) == 60

    @respx.mock
    def test_enrich_single_track_uses_relaxed_fallback_and_extracts_640px_cover(self) -> None:
        respx.post(SPOTIFY_TOKEN_URL).mock(
            return_value=httpx.Response(200, json={"access_token": "tok", "expires_in": 3600})
        )
        route = respx.get(f"{SPOTIFY_API_BASE_URL}/search").mock(
            side_effect=[
                # Pass 1 (strict field query): no match
                httpx.Response(200, json={"tracks": {"items": []}}),
                # Pass 2 (relaxed query): finds remastered track
                httpx.Response(
                    200,
                    json={
                        "tracks": {
                            "items": [
                                _spotify_track(
                                    track_id="sp_bohemian",
                                    name="Bohemian Rhapsody - Remastered 2011",
                                    album_name="A Night at the Opera",
                                )
                            ]
                        }
                    },
                ),
            ]
        )

        pending = PendingTrack(
            artist_name="Queen",
            track_name="Bohemian Rhapsody",
            album_name="A Night at the Opera",
            play_count=42,
        )

        with SpotifyClient("cid", "csecret", rate_limit_rps=0) as client:
            record = enrich_single_track(client, pending)

        assert route.call_count == 2
        assert record.match_status == "matched"
        assert record.spotify_track_id == "sp_bohemian"
        assert record.album_image_url == "https://i.scdn.co/image/large640"
        assert record.duration_ms == 354320
        assert record.isrc == "GBUM71029604"
