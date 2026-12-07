"""Incremental Last.fm artist genre-tag ingestion into bronze.lastfm_tags."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any

import psycopg

from src.config.logging import get_logger
from src.db.postgres import (
    TagRecord,
    get_artists_missing_tags,
    track_pipeline_run,
    upsert_lastfm_tags,
)
from src.ingestion.lastfm_client import LastFmClient

logger = get_logger(__name__)

COMMIT_BATCH_SIZE = 25


@dataclass(frozen=True, slots=True)
class TagsSummary:
    """Result metrics of a Last.fm tags enrichment run."""

    artists_pending: int
    artists_fetched: int
    records_loaded: int


def compute_entity_key(entity_type: str, artist_name: str, track_name: str | None = None) -> str:
    """Generate a deterministic SHA-256 key for artist or track tag records."""
    base = artist_name.strip().lower()
    if entity_type == "track" and track_name:
        base = f"{base}|{track_name.strip().lower()}"
    return hashlib.sha256(f"{entity_type}:{base}".encode()).hexdigest()


def run_lastfm_artist_tags_ingestion(
    conn: psycopg.Connection[Any],
    client: LastFmClient,
    *,
    limit: int | None = None,
    top_n_tags: int = 10,
) -> TagsSummary:
    """Fetch Last.fm top tags only for artists not yet present in bronze.lastfm_tags."""
    with track_pipeline_run(conn, "lastfm_artist_tags") as metrics:
        missing_artists = get_artists_missing_tags(conn, limit=limit)
        total_pending = len(missing_artists)

        logger.info("lastfm_tags_pending_artists", count=total_pending, limit=limit)
        if not missing_artists:
            return TagsSummary(artists_pending=0, artists_fetched=0, records_loaded=0)

        buffer: list[TagRecord] = []
        total_fetched = 0
        total_loaded = 0

        for idx, artist_name in enumerate(missing_artists, start=1):
            top_tags, raw_payload = client.get_artist_top_tags(artist_name, limit=top_n_tags)
            buffer.append(
                TagRecord(
                    entity_type="artist",
                    entity_key=compute_entity_key("artist", artist_name),
                    artist_name=artist_name,
                    track_name=None,
                    top_tags=top_tags,
                    raw_payload=raw_payload,
                )
            )
            total_fetched += 1

            if len(buffer) >= COMMIT_BATCH_SIZE or idx == total_pending:
                affected = upsert_lastfm_tags(conn, buffer)
                conn.commit()
                total_loaded += affected
                buffer.clear()
                logger.info(
                    "lastfm_tags_batch_saved",
                    processed=idx,
                    total=total_pending,
                    loaded_so_far=total_loaded,
                )

        metrics.records_extracted = total_fetched
        metrics.records_loaded = total_loaded

        return TagsSummary(
            artists_pending=total_pending,
            artists_fetched=total_fetched,
            records_loaded=total_loaded,
        )
