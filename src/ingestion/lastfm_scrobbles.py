"""Incremental, idempotent Last.fm scrobble ingestion into bronze.lastfm_scrobbles."""

from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import psycopg

from src.config.logging import get_logger
from src.db.postgres import (
    ScrobbleRecord,
    get_last_scrobble_watermark,
    track_pipeline_run,
    upsert_lastfm_scrobbles,
)
from src.ingestion.lastfm_client import LastFmClient

logger = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class IngestionSummary:
    """Result metrics of a Last.fm scrobble ingestion run."""

    pages_fetched: int
    records_extracted: int
    records_loaded: int
    now_playing_skipped: int
    watermark_from: int | None
    watermark_to: int | None


def compute_scrobble_hash(
    username: str,
    played_at_uts: int,
    artist_name: str,
    track_name: str,
) -> str:
    """Generate a deterministic SHA-256 primary key for idempotent scrobble loads."""
    canonical = (
        f"{username.strip().lower()}|"
        f"{played_at_uts}|"
        f"{artist_name.strip().lower()}|"
        f"{track_name.strip().lower()}"
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _clean_optional_str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def parse_scrobble(raw_track: dict[str, Any], username: str) -> ScrobbleRecord | None:
    """Parse a raw Last.fm track object into a ScrobbleRecord.

    Returns None for currently playing tracks (`@attr.nowplaying == "true"`)
    or malformed entries lacking a valid timestamp.
    """
    attr = raw_track.get("@attr") or {}
    if str(attr.get("nowplaying", "")).lower() == "true":
        return None

    date_info = raw_track.get("date") or {}
    uts_raw = date_info.get("uts")
    if uts_raw is None:
        return None

    played_at_uts = int(uts_raw)
    played_at_utc = datetime.fromtimestamp(played_at_uts, tz=UTC)

    artist_obj = raw_track.get("artist") or {}
    album_obj = raw_track.get("album") or {}

    track_name = str(raw_track.get("name", "")).strip()
    artist_name = str(artist_obj.get("#text", "")).strip()
    if not track_name or not artist_name:
        return None

    return ScrobbleRecord(
        scrobble_hash=compute_scrobble_hash(username, played_at_uts, artist_name, track_name),
        lastfm_username=username,
        played_at_uts=played_at_uts,
        played_at_utc=played_at_utc,
        track_name=track_name,
        track_mbid=_clean_optional_str(raw_track.get("mbid")),
        artist_name=artist_name,
        artist_mbid=_clean_optional_str(artist_obj.get("mbid")),
        album_name=_clean_optional_str(album_obj.get("#text")),
        album_mbid=_clean_optional_str(album_obj.get("mbid")),
        track_url=_clean_optional_str(raw_track.get("url")),
        raw_payload=raw_track,
    )


def _parse_page_tracks(
    raw_tracks: list[dict[str, Any]],
    username: str,
) -> tuple[list[ScrobbleRecord], int]:
    """Parse all valid scrobbles in a page and count skipped now-playing tracks."""
    records: list[ScrobbleRecord] = []
    now_playing_skipped = 0

    for raw in raw_tracks:
        attr = raw.get("@attr") or {}
        if str(attr.get("nowplaying", "")).lower() == "true":
            now_playing_skipped += 1
            continue
        parsed = parse_scrobble(raw, username)
        if parsed is not None:
            records.append(parsed)

    return records, now_playing_skipped


def run_lastfm_scrobbles_ingestion(
    conn: psycopg.Connection[Any],
    client: LastFmClient,
    username: str,
    *,
    page_size: int = 200,
    overlap_seconds: int = 60,
    from_ts_override: int | None = None,
    full_refresh: bool = False,
    max_pages: int | None = None,
) -> IngestionSummary:
    """Extract new scrobbles incrementally from Last.fm and load them into Bronze.

    Pagination strategy:
    1. Pin `to_ts` to current Unix time so pages do not drift if the user scrobbles mid-run.
    2. Fetch page 1 to discover `total_pages`.
    3. When multiple pages exist, load oldest pages first (`total_pages` down to `2`) and
       persist page 1 last. This guarantees the watermark (`MAX(played_at_uts)`) advances
       monotonically even if a large historical backfill is interrupted.
    """
    with track_pipeline_run(conn, "lastfm_scrobbles") as metrics:
        if full_refresh:
            from_ts: int | None = None
        elif from_ts_override is not None:
            from_ts = from_ts_override
        else:
            last_watermark = get_last_scrobble_watermark(conn, username)
            from_ts = (
                max(0, last_watermark - overlap_seconds) if last_watermark is not None else None
            )

        to_ts = int(time.time())
        metrics.watermark_from = from_ts

        logger.info(
            "lastfm_ingestion_window",
            username=username,
            from_ts=from_ts,
            to_ts=to_ts,
            full_refresh=full_refresh,
        )

        # Fetch page 1 first to discover pagination metadata
        first_page = client.get_recent_tracks_page(
            username,
            page=1,
            limit=page_size,
            from_ts=from_ts,
            to_ts=to_ts,
        )

        total_pages = first_page.total_pages
        if total_pages == 0 and not first_page.tracks:
            logger.info("lastfm_no_new_scrobbles", username=username, from_ts=from_ts)
            return IngestionSummary(
                pages_fetched=1,
                records_extracted=0,
                records_loaded=0,
                now_playing_skipped=0,
                watermark_from=from_ts,
                watermark_to=from_ts,
            )

        effective_total_pages = max(1, total_pages)
        if max_pages is not None:
            effective_total_pages = min(effective_total_pages, max_pages)

        logger.info(
            "lastfm_pagination_discovered",
            total_pages=total_pages,
            pages_to_process=effective_total_pages,
            reported_total_tracks=first_page.total_tracks,
        )

        pages_fetched = 1
        total_extracted = 0
        total_loaded = 0
        total_now_playing = 0
        max_seen_uts: int | None = None

        def _persist_batch(raw_tracks: list[dict[str, Any]], page_num: int) -> None:
            nonlocal total_extracted, total_loaded, total_now_playing, max_seen_uts

            records, skipped_np = _parse_page_tracks(raw_tracks, username)
            total_now_playing += skipped_np
            total_extracted += len(records)

            if records:
                inserted = upsert_lastfm_scrobbles(conn, records)
                conn.commit()
                total_loaded += inserted
                page_max_uts = max(r.played_at_uts for r in records)
                max_seen_uts = (
                    page_max_uts if max_seen_uts is None else max(max_seen_uts, page_max_uts)
                )
            else:
                inserted = 0

            logger.info(
                "lastfm_page_processed",
                page=page_num,
                total_pages=effective_total_pages,
                extracted=len(records),
                inserted=inserted,
                duplicates_skipped=len(records) - inserted,
                now_playing_skipped=skipped_np,
            )

        # Process older pages chronologically (oldest -> newest) before persisting page 1
        for page_num in range(effective_total_pages, 1, -1):
            page_data = client.get_recent_tracks_page(
                username,
                page=page_num,
                limit=page_size,
                from_ts=from_ts,
                to_ts=to_ts,
            )
            pages_fetched += 1
            _persist_batch(page_data.tracks, page_num)

        # Finally persist page 1 (newest tracks)
        _persist_batch(first_page.tracks, 1)

        metrics.records_extracted = total_extracted
        metrics.records_loaded = total_loaded
        metrics.watermark_to = max_seen_uts

        return IngestionSummary(
            pages_fetched=pages_fetched,
            records_extracted=total_extracted,
            records_loaded=total_loaded,
            now_playing_skipped=total_now_playing,
            watermark_from=from_ts,
            watermark_to=max_seen_uts,
        )
