"""PostgreSQL helpers for Bronze schema initialization, watermarks, upserts, and run audits."""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import psycopg

from src.config.logging import get_logger
from src.config.settings import BRONZE_DDL_PATH

logger = get_logger(__name__)

DEFAULT_BATCH_SIZE = 500


@dataclass(frozen=True, slots=True)
class PlayRecord:
    """Normalized Spotify play event ready for bronze.spotify_plays."""

    play_hash: str
    spotify_user_id: str
    played_at_ms: int
    played_at_utc: datetime
    spotify_track_id: str
    ms_played: int | None
    context_type: str | None
    context_uri: str | None
    source: str  # 'recently_played_api' | 'extended_history_json'
    raw_payload: dict[str, Any]


@dataclass(frozen=True, slots=True)
class SpotifyTrackRecord:
    """Official Spotify track metadata ready for bronze.spotify_tracks."""

    spotify_track_id: str
    track_name: str
    spotify_artist_id: str
    artist_name: str
    spotify_album_id: str | None
    album_name: str | None
    album_type: str | None
    album_image_url: str | None
    album_release_date: str | None
    album_release_date_precision: str | None
    duration_ms: int | None
    popularity: int | None
    explicit: bool | None
    isrc: str | None
    track_number: int | None
    disc_number: int | None
    raw_payload: dict[str, Any]


@dataclass(frozen=True, slots=True)
class SpotifyArtistRecord:
    """Official Spotify artist metadata ready for bronze.spotify_artists."""

    spotify_artist_id: str
    artist_name: str
    popularity: int | None
    followers: int | None
    genres: list[str]
    artist_image_url: str | None
    raw_payload: dict[str, Any]


@dataclass(slots=True)
class RunMetrics:
    """Mutable counters updated during a tracked pipeline execution."""

    records_extracted: int = 0
    records_loaded: int = 0
    watermark_from: int | None = None
    watermark_to: int | None = None


@contextmanager
def get_connection(database_url: str) -> Iterator[psycopg.Connection[Any]]:
    """Open a PostgreSQL connection with automatic commit/rollback lifecycle."""
    conn = psycopg.connect(database_url)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_bronze_schema(conn: psycopg.Connection[Any], ddl_path: Path = BRONZE_DDL_PATH) -> None:
    """Execute the idempotent Bronze DDL script against PostgreSQL (Docker or Neon)."""
    sql = ddl_path.read_text(encoding="utf-8")
    with conn.cursor() as cur:
        cur.execute(sql)
    conn.commit()
    logger.info("bronze_schema_initialized", ddl_path=str(ddl_path))


def get_last_play_watermark(
    conn: psycopg.Connection[Any],
    spotify_user_id: str,
    *,
    source: str | None = None,
) -> int | None:
    """Return the latest played_at_ms stored for a Spotify user, or None if empty."""
    if source:
        query = """
            SELECT MAX(played_at_ms)
            FROM bronze.spotify_plays
            WHERE spotify_user_id = %s
              AND source = %s
        """
        params: tuple[Any, ...] = (spotify_user_id, source)
    else:
        query = """
            SELECT MAX(played_at_ms)
            FROM bronze.spotify_plays
            WHERE spotify_user_id = %s
        """
        params = (spotify_user_id,)

    with conn.cursor() as cur:
        cur.execute(query, params)
        row = cur.fetchone()
    return int(row[0]) if row and row[0] is not None else None


def upsert_spotify_plays(
    conn: psycopg.Connection[Any],
    records: Sequence[PlayRecord],
    batch_size: int = DEFAULT_BATCH_SIZE,
) -> int:
    """Insert play events idempotently via unnest batches. Returns exact count of inserted rows."""
    if not records:
        return 0

    query = """
        INSERT INTO bronze.spotify_plays (
            play_hash,
            spotify_user_id,
            played_at_ms,
            played_at_utc,
            spotify_track_id,
            ms_played,
            context_type,
            context_uri,
            source,
            raw_payload
        )
        SELECT *
        FROM unnest(
            %s::varchar[],
            %s::varchar[],
            %s::bigint[],
            %s::timestamptz[],
            %s::varchar[],
            %s::integer[],
            %s::varchar[],
            %s::text[],
            %s::varchar[],
            %s::jsonb[]
        )
        ON CONFLICT (play_hash) DO NOTHING
    """

    total_inserted = 0
    with conn.cursor() as cur:
        for start in range(0, len(records), batch_size):
            batch = records[start : start + batch_size]
            params = (
                [r.play_hash for r in batch],
                [r.spotify_user_id for r in batch],
                [r.played_at_ms for r in batch],
                [r.played_at_utc for r in batch],
                [r.spotify_track_id for r in batch],
                [r.ms_played for r in batch],
                [r.context_type for r in batch],
                [r.context_uri for r in batch],
                [r.source for r in batch],
                [json.dumps(r.raw_payload, ensure_ascii=False) for r in batch],
            )
            cur.execute(query, params)
            if cur.rowcount and cur.rowcount > 0:
                total_inserted += cur.rowcount

    return total_inserted


def upsert_spotify_tracks(
    conn: psycopg.Connection[Any],
    records: Sequence[SpotifyTrackRecord],
    batch_size: int = DEFAULT_BATCH_SIZE,
) -> int:
    """Upsert official Spotify track metadata into bronze.spotify_tracks."""
    if not records:
        return 0

    # Deduplicate by spotify_track_id within the incoming batch (Postgres ON CONFLICT
    # raises CardinalityViolation if the same key appears twice in one INSERT statement).
    deduped = list({r.spotify_track_id: r for r in records}.values())

    query = """
        INSERT INTO bronze.spotify_tracks (
            spotify_track_id,
            track_name,
            spotify_artist_id,
            artist_name,
            spotify_album_id,
            album_name,
            album_type,
            album_image_url,
            album_release_date,
            album_release_date_precision,
            duration_ms,
            popularity,
            explicit,
            isrc,
            track_number,
            disc_number,
            raw_payload
        )
        SELECT *
        FROM unnest(
            %s::varchar[],
            %s::text[],
            %s::varchar[],
            %s::text[],
            %s::varchar[],
            %s::text[],
            %s::varchar[],
            %s::text[],
            %s::varchar[],
            %s::varchar[],
            %s::integer[],
            %s::smallint[],
            %s::boolean[],
            %s::varchar[],
            %s::smallint[],
            %s::smallint[],
            %s::jsonb[]
        )
        ON CONFLICT (spotify_track_id) DO UPDATE SET
            track_name                   = EXCLUDED.track_name,
            spotify_artist_id            = EXCLUDED.spotify_artist_id,
            artist_name                  = EXCLUDED.artist_name,
            spotify_album_id             = EXCLUDED.spotify_album_id,
            album_name                   = EXCLUDED.album_name,
            album_type                   = EXCLUDED.album_type,
            album_image_url              = COALESCE(
                EXCLUDED.album_image_url,
                bronze.spotify_tracks.album_image_url
            ),
            album_release_date           = EXCLUDED.album_release_date,
            album_release_date_precision = EXCLUDED.album_release_date_precision,
            duration_ms                  = EXCLUDED.duration_ms,
            popularity                   = EXCLUDED.popularity,
            explicit                     = EXCLUDED.explicit,
            isrc                         = COALESCE(EXCLUDED.isrc, bronze.spotify_tracks.isrc),
            track_number                 = EXCLUDED.track_number,
            disc_number                  = EXCLUDED.disc_number,
            raw_payload                  = EXCLUDED.raw_payload,
            enriched_at                  = NOW()
    """

    total_affected = 0
    with conn.cursor() as cur:
        for start in range(0, len(deduped), batch_size):
            batch = deduped[start : start + batch_size]
            params = (
                [r.spotify_track_id for r in batch],
                [r.track_name for r in batch],
                [r.spotify_artist_id for r in batch],
                [r.artist_name for r in batch],
                [r.spotify_album_id for r in batch],
                [r.album_name for r in batch],
                [r.album_type for r in batch],
                [r.album_image_url for r in batch],
                [r.album_release_date for r in batch],
                [r.album_release_date_precision for r in batch],
                [r.duration_ms for r in batch],
                [r.popularity for r in batch],
                [r.explicit for r in batch],
                [r.isrc for r in batch],
                [r.track_number for r in batch],
                [r.disc_number for r in batch],
                [json.dumps(r.raw_payload, ensure_ascii=False) for r in batch],
            )
            cur.execute(query, params)
            if cur.rowcount and cur.rowcount > 0:
                total_affected += cur.rowcount

    return total_affected


def get_tracks_pending_enrichment(
    conn: psycopg.Connection[Any],
    *,
    limit: int | None = None,
) -> list[str]:
    """Return spotify_track_ids in bronze.spotify_plays missing from bronze.spotify_tracks."""
    query = """
        SELECT p.spotify_track_id
        FROM bronze.spotify_plays p
        LEFT JOIN bronze.spotify_tracks t
            ON t.spotify_track_id = p.spotify_track_id
        WHERE t.spotify_track_id IS NULL
        GROUP BY p.spotify_track_id
        ORDER BY COUNT(*) DESC, p.spotify_track_id ASC
    """
    params: tuple[Any, ...] = ()
    if limit is not None:
        query += " LIMIT %s"
        params = (limit,)

    with conn.cursor() as cur:
        cur.execute(query, params)
        return [row[0] for row in cur.fetchall()]


def get_artists_pending_enrichment(
    conn: psycopg.Connection[Any],
    *,
    limit: int | None = None,
) -> list[str]:
    """Return spotify_artist_ids in bronze.spotify_tracks missing from bronze.spotify_artists."""
    query = """
        SELECT DISTINCT t.spotify_artist_id
        FROM bronze.spotify_tracks t
        LEFT JOIN bronze.spotify_artists a
            ON a.spotify_artist_id = t.spotify_artist_id
        WHERE t.spotify_artist_id IS NOT NULL
          AND a.spotify_artist_id IS NULL
        ORDER BY t.spotify_artist_id ASC
    """
    params: tuple[Any, ...] = ()
    if limit is not None:
        query += " LIMIT %s"
        params = (limit,)

    with conn.cursor() as cur:
        cur.execute(query, params)
        return [row[0] for row in cur.fetchall()]


def upsert_spotify_artists(
    conn: psycopg.Connection[Any],
    records: Sequence[SpotifyArtistRecord],
    batch_size: int = DEFAULT_BATCH_SIZE,
) -> int:
    """Upsert Spotify artist metadata into bronze.spotify_artists."""
    if not records:
        return 0

    deduped = list({r.spotify_artist_id: r for r in records}.values())

    query = """
        INSERT INTO bronze.spotify_artists (
            spotify_artist_id,
            artist_name,
            popularity,
            followers,
            genres,
            artist_image_url,
            raw_payload
        )
        SELECT *
        FROM unnest(
            %s::varchar[],
            %s::text[],
            %s::smallint[],
            %s::integer[],
            %s::jsonb[],
            %s::text[],
            %s::jsonb[]
        )
        ON CONFLICT (spotify_artist_id) DO UPDATE SET
            artist_name      = EXCLUDED.artist_name,
            popularity       = EXCLUDED.popularity,
            followers        = EXCLUDED.followers,
            genres           = EXCLUDED.genres,
            artist_image_url = COALESCE(
                EXCLUDED.artist_image_url,
                bronze.spotify_artists.artist_image_url
            ),
            raw_payload      = EXCLUDED.raw_payload,
            enriched_at      = NOW()
    """

    total_affected = 0
    with conn.cursor() as cur:
        for start in range(0, len(deduped), batch_size):
            batch = deduped[start : start + batch_size]
            params = (
                [r.spotify_artist_id for r in batch],
                [r.artist_name for r in batch],
                [r.popularity for r in batch],
                [r.followers for r in batch],
                [json.dumps(r.genres, ensure_ascii=False) for r in batch],
                [r.artist_image_url for r in batch],
                [json.dumps(r.raw_payload, ensure_ascii=False) for r in batch],
            )
            cur.execute(query, params)
            if cur.rowcount and cur.rowcount > 0:
                total_affected += cur.rowcount

    return total_affected


@contextmanager
def track_pipeline_run(
    conn: psycopg.Connection[Any],
    pipeline_name: str,
) -> Iterator[RunMetrics]:
    """Record pipeline run start/completion/failure in bronze.pipeline_runs."""
    run_id = uuid.uuid4()
    metrics = RunMetrics()

    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO bronze.pipeline_runs (run_id, pipeline_name, status)
            VALUES (%s, %s, 'running')
            """,
            (run_id, pipeline_name),
        )
    conn.commit()
    logger.info("pipeline_run_started", run_id=str(run_id), pipeline=pipeline_name)

    try:
        yield metrics
    except Exception as exc:
        conn.rollback()
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE bronze.pipeline_runs
                SET finished_at = NOW(),
                    status = 'failed',
                    records_extracted = %s,
                    records_loaded = %s,
                    watermark_from = %s,
                    watermark_to = %s,
                    error_message = %s
                WHERE run_id = %s
                """,
                (
                    metrics.records_extracted,
                    metrics.records_loaded,
                    metrics.watermark_from,
                    metrics.watermark_to,
                    str(exc)[:2000],
                    run_id,
                ),
            )
        conn.commit()
        logger.exception(
            "pipeline_run_failed",
            run_id=str(run_id),
            pipeline=pipeline_name,
            error=str(exc),
        )
        raise
    else:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE bronze.pipeline_runs
                SET finished_at = NOW(),
                    status = 'success',
                    records_extracted = %s,
                    records_loaded = %s,
                    watermark_from = %s,
                    watermark_to = %s
                WHERE run_id = %s
                """,
                (
                    metrics.records_extracted,
                    metrics.records_loaded,
                    metrics.watermark_from,
                    metrics.watermark_to,
                    run_id,
                ),
            )
        conn.commit()
        logger.info(
            "pipeline_run_succeeded",
            run_id=str(run_id),
            pipeline=pipeline_name,
            records_extracted=metrics.records_extracted,
            records_loaded=metrics.records_loaded,
            watermark_from=metrics.watermark_from,
            watermark_to=metrics.watermark_to,
        )
