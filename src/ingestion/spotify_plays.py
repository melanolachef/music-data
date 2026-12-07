"""Incremental Spotify recently-played ingestion + automatic track & artist Bronze persistence."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import psycopg

from src.config.logging import get_logger
from src.db.postgres import (
    PlayRecord,
    SpotifyArtistRecord,
    SpotifyTrackRecord,
    get_artists_pending_enrichment,
    get_last_play_watermark,
    get_tracks_pending_enrichment,
    track_pipeline_run,
    upsert_spotify_artists,
    upsert_spotify_plays,
    upsert_spotify_tracks,
)
from src.ingestion.spotify_client import SpotifyClient

logger = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class RecentlyPlayedSummary:
    """Result metrics of an incremental Spotify recently-played ingestion run."""

    spotify_user_id: str
    plays_extracted: int
    plays_loaded: int
    tracks_upserted: int
    artists_loaded: int
    watermark_from: int | None
    watermark_to: int | None


@dataclass(frozen=True, slots=True)
class MetadataEnrichmentSummary:
    """Result metrics of batch track & artist metadata enrichment."""

    tracks_pending: int
    tracks_loaded: int
    artists_pending: int
    artists_loaded: int


def compute_play_hash(spotify_user_id: str, played_at_ms: int, spotify_track_id: str) -> str:
    """Generate a deterministic SHA-256 primary key for idempotent play persistence."""
    canonical = f"{spotify_user_id.strip().lower()}|{played_at_ms}|{spotify_track_id.strip()}"
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def parse_iso_timestamp_to_utc(iso_str: str) -> tuple[datetime, int]:
    """Parse Spotify ISO-8601 UTC timestamp (e.g. '2026-12-07T14:22:10.123Z') to (dt, epoch_ms)."""
    normalized = iso_str.strip()
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    dt = datetime.fromisoformat(normalized).astimezone(UTC)
    return dt, int(dt.timestamp() * 1000)


def extract_best_image_url(images: list[dict[str, Any]] | None) -> str | None:
    """Pick the highest-resolution image URL from a Spotify images array (ideal for 3D covers)."""
    if not images:
        return None
    valid = [img for img in images if isinstance(img, dict) and img.get("url")]
    if not valid:
        return None
    best = max(valid, key=lambda img: int(img.get("width") or 0))
    return str(best["url"])


def parse_spotify_track_object(raw_track: dict[str, Any]) -> SpotifyTrackRecord | None:
    """Convert an official Spotify track JSON object into a SpotifyTrackRecord."""
    track_id = str(raw_track.get("id") or "").strip()
    track_name = str(raw_track.get("name") or "").strip()
    if not track_id or not track_name:
        return None

    artists = raw_track.get("artists") or []
    primary_artist = artists[0] if artists else {}
    artist_id = str(primary_artist.get("id") or "").strip()
    artist_name = str(primary_artist.get("name") or "").strip()
    if not artist_id or not artist_name:
        return None

    album = raw_track.get("album") or {}
    external_ids = raw_track.get("external_ids") or {}

    return SpotifyTrackRecord(
        spotify_track_id=track_id,
        track_name=track_name,
        spotify_artist_id=artist_id,
        artist_name=artist_name,
        spotify_album_id=album.get("id"),
        album_name=album.get("name"),
        album_type=album.get("album_type"),
        album_image_url=extract_best_image_url(album.get("images")),
        album_release_date=album.get("release_date"),
        album_release_date_precision=album.get("release_date_precision"),
        duration_ms=(
            int(raw_track["duration_ms"]) if raw_track.get("duration_ms") is not None else None
        ),
        popularity=(
            int(raw_track["popularity"]) if raw_track.get("popularity") is not None else None
        ),
        explicit=bool(raw_track["explicit"]) if raw_track.get("explicit") is not None else None,
        isrc=external_ids.get("isrc"),
        track_number=(
            int(raw_track["track_number"]) if raw_track.get("track_number") is not None else None
        ),
        disc_number=(
            int(raw_track["disc_number"]) if raw_track.get("disc_number") is not None else None
        ),
        raw_payload=raw_track,
    )


def parse_recently_played_item(
    item: dict[str, Any],
    spotify_user_id: str,
) -> tuple[PlayRecord, SpotifyTrackRecord] | None:
    """Parse one item from GET /v1/me/player/recently-played into (PlayRecord, TrackRecord)."""
    played_at_raw = item.get("played_at")
    raw_track = item.get("track")
    if not played_at_raw or not isinstance(raw_track, dict):
        return None

    track_record = parse_spotify_track_object(raw_track)
    if track_record is None:
        return None

    played_at_utc, played_at_ms = parse_iso_timestamp_to_utc(str(played_at_raw))
    context = item.get("context") or {}

    play_record = PlayRecord(
        play_hash=compute_play_hash(spotify_user_id, played_at_ms, track_record.spotify_track_id),
        spotify_user_id=spotify_user_id,
        played_at_ms=played_at_ms,
        played_at_utc=played_at_utc,
        spotify_track_id=track_record.spotify_track_id,
        ms_played=track_record.duration_ms,
        context_type=context.get("type"),
        context_uri=context.get("uri"),
        source="recently_played_api",
        raw_payload=item,
    )
    return play_record, track_record


def run_spotify_metadata_enrichment(
    conn: psycopg.Connection[Any],
    client: SpotifyClient,
    *,
    tracks_limit: int | None = None,
    artists_limit: int | None = None,
) -> MetadataEnrichmentSummary:
    """Enrich any tracks or artists missing from Bronze in batches of 50 IDs per request."""
    with track_pipeline_run(conn, "spotify_metadata_enrichment") as metrics:
        pending_tracks = get_tracks_pending_enrichment(conn, limit=tracks_limit)
        tracks_loaded = 0
        if pending_tracks:
            raw_tracks = client.get_tracks_batch(pending_tracks)
            parsed_tracks = [
                rec for raw in raw_tracks if (rec := parse_spotify_track_object(raw)) is not None
            ]
            tracks_loaded = upsert_spotify_tracks(conn, parsed_tracks)
            conn.commit()
            logger.info(
                "spotify_tracks_batch_enriched",
                pending=len(pending_tracks),
                loaded=tracks_loaded,
            )

        pending_artists = get_artists_pending_enrichment(conn, limit=artists_limit)
        artists_loaded = 0
        if pending_artists:
            raw_artists = client.get_artists_batch(pending_artists)
            artist_records = [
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
            artists_loaded = upsert_spotify_artists(conn, artist_records)
            conn.commit()
            logger.info(
                "spotify_artists_batch_enriched",
                pending=len(pending_artists),
                loaded=artists_loaded,
            )

        metrics.records_extracted = len(pending_tracks) + len(pending_artists)
        metrics.records_loaded = tracks_loaded + artists_loaded

        return MetadataEnrichmentSummary(
            tracks_pending=len(pending_tracks),
            tracks_loaded=tracks_loaded,
            artists_pending=len(pending_artists),
            artists_loaded=artists_loaded,
        )


def run_spotify_recently_played_ingestion(
    conn: psycopg.Connection[Any],
    client: SpotifyClient,
    *,
    overlap_ms: int = 60_000,
    ignore_watermark: bool = False,
) -> RecentlyPlayedSummary:
    """Incrementally fetch newly played tracks from Spotify and load plays, tracks, and artists."""
    with track_pipeline_run(conn, "spotify_recently_played") as metrics:
        user_profile = client.get_current_user()
        spotify_user_id = str(user_profile.get("id") or "spotify_user")

        after_ms: int | None = None
        if not ignore_watermark:
            last_wm = get_last_play_watermark(conn, spotify_user_id, source="recently_played_api")
            if last_wm is not None:
                after_ms = max(0, last_wm - overlap_ms)

        metrics.watermark_from = after_ms
        logger.info(
            "spotify_recently_played_fetch",
            spotify_user_id=spotify_user_id,
            after_ms=after_ms,
        )

        items = client.get_recently_played(after_ms=after_ms, limit=50)
        plays: list[PlayRecord] = []
        tracks: list[SpotifyTrackRecord] = []

        for item in items:
            parsed = parse_recently_played_item(item, spotify_user_id)
            if parsed is not None:
                play_rec, track_rec = parsed
                plays.append(play_rec)
                tracks.append(track_rec)

        tracks_upserted = upsert_spotify_tracks(conn, tracks)
        plays_loaded = upsert_spotify_plays(conn, plays)
        conn.commit()

        max_ms = max((p.played_at_ms for p in plays), default=after_ms)
        metrics.records_extracted = len(plays)
        metrics.records_loaded = plays_loaded
        metrics.watermark_to = max_ms

        logger.info(
            "spotify_recently_played_persisted",
            extracted=len(plays),
            plays_loaded=plays_loaded,
            duplicates_skipped=len(plays) - plays_loaded,
            tracks_upserted=tracks_upserted,
        )

    # Enrich any newly discovered artists right away in batches of 50
    meta_summary = run_spotify_metadata_enrichment(conn, client)

    return RecentlyPlayedSummary(
        spotify_user_id=spotify_user_id,
        plays_extracted=len(plays),
        plays_loaded=plays_loaded,
        tracks_upserted=tracks_upserted,
        artists_loaded=meta_summary.artists_loaded,
        watermark_from=after_ms,
        watermark_to=max_ms,
    )
