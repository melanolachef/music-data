"""Incremental Spotify track & artist enrichment pipelines for the Bronze layer."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import psycopg

from src.config.logging import get_logger
from src.db.postgres import (
    PendingTrack,
    SpotifyArtistRecord,
    SpotifyTrackRecord,
    get_spotify_artists_pending_enrichment,
    get_tracks_pending_spotify_enrichment,
    track_pipeline_run,
    upsert_spotify_artists,
    upsert_spotify_tracks_enrichment,
)
from src.ingestion.spotify_client import SpotifyAPIError, SpotifyClient
from src.ingestion.spotify_matcher import (
    MatchResult,
    build_search_queries,
    compute_lastfm_track_key,
    select_best_match,
)

logger = get_logger(__name__)

COMMIT_BATCH_SIZE = 25


@dataclass(frozen=True, slots=True)
class TrackEnrichmentSummary:
    """Metrics produced by a Spotify tracks enrichment run."""

    tracks_pending: int
    tracks_processed: int
    matched: int
    low_confidence: int
    not_found: int
    errors: int

    @property
    def match_rate_pct(self) -> float:
        if self.tracks_processed == 0:
            return 0.0
        return round((self.matched / self.tracks_processed) * 100.0, 2)


@dataclass(frozen=True, slots=True)
class ArtistEnrichmentSummary:
    """Metrics produced by a Spotify artists batch enrichment run."""

    artists_pending: int
    artists_loaded: int


def extract_best_image_url(images: list[dict[str, Any]] | None) -> str | None:
    """Pick the highest-resolution image URL from a Spotify images array (ideal for 3D covers)."""
    if not images:
        return None
    valid = [img for img in images if isinstance(img, dict) and img.get("url")]
    if not valid:
        return None
    best = max(valid, key=lambda img: int(img.get("width") or 0))
    return str(best["url"])


def build_spotify_track_record(
    pending: PendingTrack,
    match: MatchResult,
) -> SpotifyTrackRecord:
    """Convert a PendingTrack + MatchResult into a Bronze persistence record."""
    track_key = compute_lastfm_track_key(pending.artist_name, pending.track_name)

    if match.match_status == "matched" and match.candidate is not None:
        cand = match.candidate
        artists = cand.get("artists") or []
        primary_artist = artists[0] if artists else {}
        album = cand.get("album") or {}
        external_ids = cand.get("external_ids") or {}

        return SpotifyTrackRecord(
            lastfm_track_key=track_key,
            lastfm_artist_name=pending.artist_name,
            lastfm_track_name=pending.track_name,
            lastfm_album_name=pending.album_name,
            match_status="matched",
            match_score=match.match_score,
            match_method=match.match_method,
            spotify_track_id=cand.get("id"),
            spotify_track_name=cand.get("name"),
            spotify_artist_id=primary_artist.get("id"),
            spotify_artist_name=primary_artist.get("name"),
            spotify_album_id=album.get("id"),
            spotify_album_name=album.get("name"),
            album_image_url=extract_best_image_url(album.get("images")),
            album_release_date=album.get("release_date"),
            album_release_date_precision=album.get("release_date_precision"),
            duration_ms=int(cand["duration_ms"]) if cand.get("duration_ms") is not None else None,
            popularity=int(cand["popularity"]) if cand.get("popularity") is not None else None,
            explicit=bool(cand["explicit"]) if cand.get("explicit") is not None else None,
            isrc=external_ids.get("isrc"),
            raw_payload=cand,
        )

    # Negative cache entry (not_found or low_confidence) prevents redundant daily API lookups
    diagnostic_payload: dict[str, Any] | None = None
    if match.candidate is not None:
        rejected_artists = [a.get("name") for a in (match.candidate.get("artists") or [])]
        diagnostic_payload = {
            "best_rejected_candidate": {
                "spotify_track_id": match.candidate.get("id"),
                "name": match.candidate.get("name"),
                "artists": rejected_artists,
                "album": (match.candidate.get("album") or {}).get("name"),
            }
        }

    return SpotifyTrackRecord(
        lastfm_track_key=track_key,
        lastfm_artist_name=pending.artist_name,
        lastfm_track_name=pending.track_name,
        lastfm_album_name=pending.album_name,
        match_status=match.match_status,
        match_score=match.match_score,
        match_method=match.match_method,
        spotify_track_id=None,
        spotify_track_name=None,
        spotify_artist_id=None,
        spotify_artist_name=None,
        spotify_album_id=None,
        spotify_album_name=None,
        album_image_url=None,
        album_release_date=None,
        album_release_date_precision=None,
        duration_ms=None,
        popularity=None,
        explicit=None,
        isrc=None,
        raw_payload=diagnostic_payload,
    )


def enrich_single_track(
    client: SpotifyClient,
    pending: PendingTrack,
    *,
    min_match_score: float = 75.0,
) -> SpotifyTrackRecord:
    """Run two-stage Spotify search & matching for a single Last.fm track."""
    strict_query, relaxed_query = build_search_queries(pending.artist_name, pending.track_name)

    try:
        # Pass 1: strict field-filtered search
        strict_candidates = client.search_tracks(strict_query, limit=5)
        best_match = select_best_match(
            pending.artist_name,
            pending.track_name,
            pending.album_name,
            strict_candidates,
            min_match_score=min_match_score,
        )

        # Pass 2: relaxed fallback search only if Pass 1 did not yield a reliable match
        if best_match.match_status != "matched" and relaxed_query:
            relaxed_candidates = client.search_tracks(relaxed_query, limit=5)
            fallback_match = select_best_match(
                pending.artist_name,
                pending.track_name,
                pending.album_name,
                relaxed_candidates,
                min_match_score=min_match_score,
            )
            if fallback_match.match_status == "matched" or (
                best_match.match_status != "matched"
                and fallback_match.match_score > best_match.match_score
            ):
                best_match = fallback_match

        return build_spotify_track_record(pending, best_match)

    except SpotifyAPIError as exc:
        # Fail fast on authentication/authorization errors
        if exc.status_code in {401, 403}:
            raise
        logger.warning(
            "spotify_track_enrichment_error",
            artist=pending.artist_name,
            track=pending.track_name,
            error=str(exc),
        )
        return SpotifyTrackRecord(
            lastfm_track_key=compute_lastfm_track_key(pending.artist_name, pending.track_name),
            lastfm_artist_name=pending.artist_name,
            lastfm_track_name=pending.track_name,
            lastfm_album_name=pending.album_name,
            match_status="error",
            match_score=None,
            match_method=None,
            spotify_track_id=None,
            spotify_track_name=None,
            spotify_artist_id=None,
            spotify_artist_name=None,
            spotify_album_id=None,
            spotify_album_name=None,
            album_image_url=None,
            album_release_date=None,
            album_release_date_precision=None,
            duration_ms=None,
            popularity=None,
            explicit=None,
            isrc=None,
            raw_payload={"error": str(exc)},
        )


def run_spotify_tracks_enrichment(
    conn: psycopg.Connection[Any],
    client: SpotifyClient,
    *,
    limit: int | None = None,
    min_match_score: float = 75.0,
    retry_not_found_after_days: int | None = None,
) -> TrackEnrichmentSummary:
    """Enrich only new (or retry-eligible) Last.fm tracks via Spotify Web API."""
    with track_pipeline_run(conn, "spotify_tracks_enrichment") as metrics:
        pending_tracks = get_tracks_pending_spotify_enrichment(
            conn,
            limit=limit,
            retry_not_found_after_days=retry_not_found_after_days,
        )
        total_pending = len(pending_tracks)
        logger.info("spotify_tracks_pending", count=total_pending, limit=limit)

        if not pending_tracks:
            return TrackEnrichmentSummary(
                tracks_pending=0,
                tracks_processed=0,
                matched=0,
                low_confidence=0,
                not_found=0,
                errors=0,
            )

        buffer: list[SpotifyTrackRecord] = []
        counts = {"matched": 0, "low_confidence": 0, "not_found": 0, "error": 0}
        total_loaded = 0

        for idx, pending in enumerate(pending_tracks, start=1):
            record = enrich_single_track(client, pending, min_match_score=min_match_score)
            buffer.append(record)
            counts[record.match_status] = counts.get(record.match_status, 0) + 1

            if len(buffer) >= COMMIT_BATCH_SIZE or idx == total_pending:
                affected = upsert_spotify_tracks_enrichment(conn, buffer)
                conn.commit()
                total_loaded += affected
                buffer.clear()
                logger.info(
                    "spotify_tracks_batch_saved",
                    processed=idx,
                    total=total_pending,
                    matched=counts["matched"],
                    low_confidence=counts["low_confidence"],
                    not_found=counts["not_found"],
                    errors=counts["error"],
                )

        metrics.records_extracted = total_pending
        metrics.records_loaded = total_loaded

        return TrackEnrichmentSummary(
            tracks_pending=total_pending,
            tracks_processed=total_pending,
            matched=counts["matched"],
            low_confidence=counts["low_confidence"],
            not_found=counts["not_found"],
            errors=counts["error"],
        )


def run_spotify_artists_enrichment(
    conn: psycopg.Connection[Any],
    client: SpotifyClient,
    *,
    limit: int | None = None,
) -> ArtistEnrichmentSummary:
    """Enrich new matched Spotify artist IDs in batches of 50 into bronze.spotify_artists."""
    with track_pipeline_run(conn, "spotify_artists_enrichment") as metrics:
        pending_ids = get_spotify_artists_pending_enrichment(conn, limit=limit)
        total_pending = len(pending_ids)
        logger.info("spotify_artists_pending", count=total_pending, limit=limit)

        if not pending_ids:
            return ArtistEnrichmentSummary(artists_pending=0, artists_loaded=0)

        raw_artists = client.get_artists_batch(pending_ids)
        records = [
            SpotifyArtistRecord(
                spotify_artist_id=str(artist["id"]),
                artist_name=str(artist.get("name") or ""),
                popularity=(
                    int(artist["popularity"]) if artist.get("popularity") is not None else None
                ),
                followers=(
                    int((artist.get("followers") or {}).get("total"))
                    if (artist.get("followers") or {}).get("total") is not None
                    else None
                ),
                genres=[str(g) for g in (artist.get("genres") or []) if g],
                artist_image_url=extract_best_image_url(artist.get("images")),
                raw_payload=artist,
            )
            for artist in raw_artists
        ]

        loaded = upsert_spotify_artists(conn, records)
        conn.commit()

        metrics.records_extracted = len(raw_artists)
        metrics.records_loaded = loaded

        logger.info(
            "spotify_artists_saved",
            pending=total_pending,
            fetched=len(raw_artists),
            loaded=loaded,
        )
        return ArtistEnrichmentSummary(artists_pending=total_pending, artists_loaded=loaded)
