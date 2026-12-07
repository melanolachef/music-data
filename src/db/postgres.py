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
class ScrobbleRecord:
    """Normalized scrobble payload ready for Bronze persistence."""

    scrobble_hash: str
    lastfm_username: str
    played_at_uts: int
    played_at_utc: datetime
    track_name: str
    track_mbid: str | None
    artist_name: str
    artist_mbid: str | None
    album_name: str | None
    album_mbid: str | None
    track_url: str | None
    raw_payload: dict[str, Any]


@dataclass(frozen=True, slots=True)
class TagRecord:
    """Normalized Last.fm top-tags payload ready for Bronze persistence."""

    entity_type: str
    entity_key: str
    artist_name: str
    track_name: str | None
    top_tags: list[dict[str, Any]]
    raw_payload: dict[str, Any]


@dataclass(frozen=True, slots=True)
class PendingTrack:
    """Distinct Last.fm track waiting for Spotify enrichment."""

    artist_name: str
    track_name: str
    album_name: str | None
    play_count: int


@dataclass(frozen=True, slots=True)
class SpotifyTrackRecord:
    """Enriched track payload (or negative cache entry) for bronze.spotify_tracks_enrichment."""

    lastfm_track_key: str
    lastfm_artist_name: str
    lastfm_track_name: str
    lastfm_album_name: str | None
    match_status: str
    match_score: float | None
    match_method: str | None
    spotify_track_id: str | None
    spotify_track_name: str | None
    spotify_artist_id: str | None
    spotify_artist_name: str | None
    spotify_album_id: str | None
    spotify_album_name: str | None
    album_image_url: str | None
    album_release_date: str | None
    album_release_date_precision: str | None
    duration_ms: int | None
    popularity: int | None
    explicit: bool | None
    isrc: str | None
    raw_payload: dict[str, Any] | None


@dataclass(frozen=True, slots=True)
class SpotifyArtistRecord:
    """Enriched Spotify artist metadata for bronze.spotify_artists."""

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


def get_last_scrobble_watermark(conn: psycopg.Connection[Any], username: str) -> int | None:
    """Return the latest played_at_uts stored for a Last.fm user, or None if empty."""
    query = """
        SELECT MAX(played_at_uts)
        FROM bronze.lastfm_scrobbles
        WHERE lastfm_username = %s
    """
    with conn.cursor() as cur:
        cur.execute(query, (username,))
        row = cur.fetchone()
    return int(row[0]) if row and row[0] is not None else None


def upsert_lastfm_scrobbles(
    conn: psycopg.Connection[Any],
    records: Sequence[ScrobbleRecord],
    batch_size: int = DEFAULT_BATCH_SIZE,
) -> int:
    """Insert scrobbles idempotently using unnest batches. Returns exact count of inserted rows."""
    if not records:
        return 0

    query = """
        INSERT INTO bronze.lastfm_scrobbles (
            scrobble_hash,
            lastfm_username,
            played_at_uts,
            played_at_utc,
            track_name,
            track_mbid,
            artist_name,
            artist_mbid,
            album_name,
            album_mbid,
            track_url,
            raw_payload
        )
        SELECT *
        FROM unnest(
            %s::varchar[],
            %s::varchar[],
            %s::bigint[],
            %s::timestamptz[],
            %s::text[],
            %s::varchar[],
            %s::text[],
            %s::varchar[],
            %s::text[],
            %s::varchar[],
            %s::text[],
            %s::jsonb[]
        )
        ON CONFLICT (scrobble_hash) DO NOTHING
    """

    total_inserted = 0
    with conn.cursor() as cur:
        for start in range(0, len(records), batch_size):
            batch = records[start : start + batch_size]
            params = (
                [r.scrobble_hash for r in batch],
                [r.lastfm_username for r in batch],
                [r.played_at_uts for r in batch],
                [r.played_at_utc for r in batch],
                [r.track_name for r in batch],
                [r.track_mbid for r in batch],
                [r.artist_name for r in batch],
                [r.artist_mbid for r in batch],
                [r.album_name for r in batch],
                [r.album_mbid for r in batch],
                [r.track_url for r in batch],
                [json.dumps(r.raw_payload, ensure_ascii=False) for r in batch],
            )
            cur.execute(query, params)
            if cur.rowcount and cur.rowcount > 0:
                total_inserted += cur.rowcount

    return total_inserted


def get_artists_missing_tags(
    conn: psycopg.Connection[Any],
    limit: int | None = None,
) -> list[str]:
    """Return distinct artists from scrobbles that do not yet have artist tags in Bronze."""
    query = """
        WITH distinct_artists AS (
            SELECT
                LOWER(TRIM(artist_name)) AS artist_norm,
                MIN(artist_name) AS artist_name,
                COUNT(*) AS play_count
            FROM bronze.lastfm_scrobbles
            GROUP BY LOWER(TRIM(artist_name))
        )
        SELECT da.artist_name
        FROM distinct_artists da
        LEFT JOIN bronze.lastfm_tags t
            ON t.entity_type = 'artist'
           AND LOWER(TRIM(t.artist_name)) = da.artist_norm
        WHERE t.entity_key IS NULL
        ORDER BY da.play_count DESC, da.artist_name ASC
    """
    params: tuple[Any, ...] = ()
    if limit is not None:
        query += " LIMIT %s"
        params = (limit,)

    with conn.cursor() as cur:
        cur.execute(query, params)
        return [row[0] for row in cur.fetchall()]


def upsert_lastfm_tags(
    conn: psycopg.Connection[Any],
    records: Sequence[TagRecord],
    batch_size: int = DEFAULT_BATCH_SIZE,
) -> int:
    """Upsert Last.fm artist/track tags into Bronze. Returns number of affected rows."""
    if not records:
        return 0

    query = """
        INSERT INTO bronze.lastfm_tags (
            entity_type,
            entity_key,
            artist_name,
            track_name,
            top_tags,
            raw_payload
        )
        SELECT *
        FROM unnest(
            %s::varchar[],
            %s::varchar[],
            %s::text[],
            %s::text[],
            %s::jsonb[],
            %s::jsonb[]
        )
        ON CONFLICT (entity_type, entity_key) DO UPDATE SET
            top_tags = EXCLUDED.top_tags,
            raw_payload = EXCLUDED.raw_payload,
            fetched_at = NOW()
    """

    total_affected = 0
    with conn.cursor() as cur:
        for start in range(0, len(records), batch_size):
            batch = records[start : start + batch_size]
            params = (
                [r.entity_type for r in batch],
                [r.entity_key for r in batch],
                [r.artist_name for r in batch],
                [r.track_name for r in batch],
                [json.dumps(r.top_tags, ensure_ascii=False) for r in batch],
                [json.dumps(r.raw_payload, ensure_ascii=False) for r in batch],
            )
            cur.execute(query, params)
            if cur.rowcount and cur.rowcount > 0:
                total_affected += cur.rowcount

    return total_affected


def get_tracks_pending_spotify_enrichment(
    conn: psycopg.Connection[Any],
    *,
    limit: int | None = None,
    retry_errors: bool = True,
    retry_not_found_after_days: int | None = None,
) -> list[PendingTrack]:
    """Return distinct Last.fm tracks not yet enriched in bronze.spotify_tracks_enrichment.

    Ordered by play_count DESC so the most listened tracks and albums are enriched first.
    """
    where_clauses = ["e.lastfm_track_key IS NULL"]
    params: list[Any] = []

    if retry_errors:
        where_clauses.append("(e.match_status = 'error' AND e.retry_count < 3)")
    if retry_not_found_after_days is not None:
        where_clauses.append(
            "(e.match_status IN ('not_found', 'low_confidence') "
            "AND e.enriched_at < NOW() - (%s || ' days')::interval)"
        )
        params.append(retry_not_found_after_days)

    where_sql = " OR ".join(where_clauses)

    query = f"""
        WITH distinct_tracks AS (
            SELECT
                REGEXP_REPLACE(LOWER(TRIM(artist_name)), '\\s+', ' ', 'g') AS artist_norm,
                REGEXP_REPLACE(LOWER(TRIM(track_name)), '\\s+', ' ', 'g')  AS track_norm,
                MIN(artist_name) AS artist_name,
                MIN(track_name)  AS track_name,
                MODE() WITHIN GROUP (ORDER BY album_name)
                    FILTER (WHERE album_name IS NOT NULL AND TRIM(album_name) <> '') AS album_name,
                COUNT(*) AS play_count
            FROM bronze.lastfm_scrobbles
            GROUP BY 1, 2
        )
        SELECT
            dt.artist_name,
            dt.track_name,
            dt.album_name,
            dt.play_count
        FROM distinct_tracks dt
        LEFT JOIN bronze.spotify_tracks_enrichment e
            ON REGEXP_REPLACE(LOWER(TRIM(e.lastfm_artist_name)), '\\s+', ' ', 'g') = dt.artist_norm
           AND REGEXP_REPLACE(LOWER(TRIM(e.lastfm_track_name)), '\\s+', ' ', 'g')  = dt.track_norm
        WHERE {where_sql}
        ORDER BY dt.play_count DESC, dt.artist_name ASC, dt.track_name ASC
    """

    if limit is not None:
        query += " LIMIT %s"
        params.append(limit)

    with conn.cursor() as cur:
        cur.execute(query, tuple(params))
        return [
            PendingTrack(
                artist_name=row[0],
                track_name=row[1],
                album_name=row[2],
                play_count=int(row[3]),
            )
            for row in cur.fetchall()
        ]


def upsert_spotify_tracks_enrichment(
    conn: psycopg.Connection[Any],
    records: Sequence[SpotifyTrackRecord],
    batch_size: int = DEFAULT_BATCH_SIZE,
) -> int:
    """Upsert Spotify track enrichment rows (including negative cache entries)."""
    if not records:
        return 0

    query = """
        INSERT INTO bronze.spotify_tracks_enrichment (
            lastfm_track_key,
            lastfm_artist_name,
            lastfm_track_name,
            lastfm_album_name,
            match_status,
            match_score,
            match_method,
            spotify_track_id,
            spotify_track_name,
            spotify_artist_id,
            spotify_artist_name,
            spotify_album_id,
            spotify_album_name,
            album_image_url,
            album_release_date,
            album_release_date_precision,
            duration_ms,
            popularity,
            explicit,
            isrc,
            raw_payload
        )
        SELECT *
        FROM unnest(
            %s::varchar[],
            %s::text[],
            %s::text[],
            %s::text[],
            %s::varchar[],
            %s::numeric[],
            %s::varchar[],
            %s::varchar[],
            %s::text[],
            %s::varchar[],
            %s::text[],
            %s::varchar[],
            %s::text[],
            %s::text[],
            %s::varchar[],
            %s::varchar[],
            %s::integer[],
            %s::smallint[],
            %s::boolean[],
            %s::varchar[],
            %s::jsonb[]
        )
        ON CONFLICT (lastfm_track_key) DO UPDATE SET
            lastfm_album_name            = COALESCE(
                EXCLUDED.lastfm_album_name,
                bronze.spotify_tracks_enrichment.lastfm_album_name
            ),
            match_status                 = EXCLUDED.match_status,
            match_score                  = EXCLUDED.match_score,
            match_method                 = EXCLUDED.match_method,
            spotify_track_id             = EXCLUDED.spotify_track_id,
            spotify_track_name           = EXCLUDED.spotify_track_name,
            spotify_artist_id            = EXCLUDED.spotify_artist_id,
            spotify_artist_name          = EXCLUDED.spotify_artist_name,
            spotify_album_id             = EXCLUDED.spotify_album_id,
            spotify_album_name           = EXCLUDED.spotify_album_name,
            album_image_url              = EXCLUDED.album_image_url,
            album_release_date           = EXCLUDED.album_release_date,
            album_release_date_precision = EXCLUDED.album_release_date_precision,
            duration_ms                  = EXCLUDED.duration_ms,
            popularity                   = EXCLUDED.popularity,
            explicit                     = EXCLUDED.explicit,
            isrc                         = EXCLUDED.isrc,
            raw_payload                  = EXCLUDED.raw_payload,
            retry_count                  = CASE
                WHEN EXCLUDED.match_status = 'error'
                    THEN bronze.spotify_tracks_enrichment.retry_count + 1
                ELSE 0
            END,
            enriched_at                  = NOW()
    """

    total_affected = 0
    with conn.cursor() as cur:
        for start in range(0, len(records), batch_size):
            batch = records[start : start + batch_size]
            params = (
                [r.lastfm_track_key for r in batch],
                [r.lastfm_artist_name for r in batch],
                [r.lastfm_track_name for r in batch],
                [r.lastfm_album_name for r in batch],
                [r.match_status for r in batch],
                [r.match_score for r in batch],
                [r.match_method for r in batch],
                [r.spotify_track_id for r in batch],
                [r.spotify_track_name for r in batch],
                [r.spotify_artist_id for r in batch],
                [r.spotify_artist_name for r in batch],
                [r.spotify_album_id for r in batch],
                [r.spotify_album_name for r in batch],
                [r.album_image_url for r in batch],
                [r.album_release_date for r in batch],
                [r.album_release_date_precision for r in batch],
                [r.duration_ms for r in batch],
                [r.popularity for r in batch],
                [r.explicit for r in batch],
                [r.isrc for r in batch],
                [
                    json.dumps(r.raw_payload, ensure_ascii=False)
                    if r.raw_payload is not None
                    else None
                    for r in batch
                ],
            )
            cur.execute(query, params)
            if cur.rowcount and cur.rowcount > 0:
                total_affected += cur.rowcount

    return total_affected


def get_spotify_artists_pending_enrichment(
    conn: psycopg.Connection[Any],
    *,
    limit: int | None = None,
) -> list[str]:
    """Return distinct Spotify artist IDs from matched tracks not yet in bronze.spotify_artists."""
    query = """
        SELECT DISTINCT e.spotify_artist_id
        FROM bronze.spotify_tracks_enrichment e
        LEFT JOIN bronze.spotify_artists a
            ON a.spotify_artist_id = e.spotify_artist_id
        WHERE e.match_status = 'matched'
          AND e.spotify_artist_id IS NOT NULL
          AND a.spotify_artist_id IS NULL
        ORDER BY e.spotify_artist_id ASC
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
            artist_image_url = EXCLUDED.artist_image_url,
            raw_payload      = EXCLUDED.raw_payload,
            enriched_at      = NOW()
    """

    total_affected = 0
    with conn.cursor() as cur:
        for start in range(0, len(records), batch_size):
            batch = records[start : start + batch_size]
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
