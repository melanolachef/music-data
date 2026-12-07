"""Query service powering the 3D Vinyl Room directly from the Gold Star Schema."""

from __future__ import annotations

from typing import Any

import psycopg

from src.api.demo_data import deterministic_spine_color, get_demo_shelf_payload
from src.config.logging import get_logger
from src.config.settings import Settings
from src.db.postgres import get_connection

logger = get_logger(__name__)


def _period_to_interval_days(period: str) -> int | None:
    return {
        "7d": 7,
        "30d": 30,
        "90d": 90,
        "365d": 365,
        "all": None,
    }.get(period)


def _derive_archetype(discovery_pct: float, peak_period: str) -> str:
    if peak_period == "Madrugada":
        return "Coruja da Madrugada"
    if discovery_pct >= 55.0:
        return "Explorador Sonoro"
    if discovery_pct <= 25.0:
        return "Fiel aos Clássicos"
    return "Curador de Álbuns"


def fetch_gold_vinyl_shelf(
    settings: Settings,
    *,
    period: str = "all",
    limit: int = 18,
) -> dict[str, Any]:
    """Read the vinyl shelf and KPIs directly from the Gold Star Schema.

    Falls back gracefully to the curated audiophile demo shelf when the Gold
    tables are empty or PostgreSQL is unavailable.
    """
    days = _period_to_interval_days(period)
    date_filter = ""
    params: list[Any] = []
    if days is not None:
        date_filter = "AND f.played_at_utc >= NOW() - (%s || ' days')::interval"
        params.append(days)

    try:
        with get_connection(settings.database_url) as conn, conn.cursor() as cur:
            # 1. Global KPIs from Gold Star Schema
            cur.execute(
                f"""
                WITH base AS (
                    SELECT
                        f.scrobble_sk,
                        f.spotify_user_id,
                        f.musica_sk,
                        f.artista_sk,
                        f.played_at_utc,
                        f.periodo_dia,
                        coalesce(f.duration_minutes, 3.5) AS dur_min,
                        t.data,
                        m.primary_genre,
                        row_number() OVER (
                            PARTITION BY f.spotify_user_id, f.musica_sk
                            ORDER BY f.played_at_utc
                        ) AS track_seq,
                        lag(f.played_at_utc) OVER (
                            PARTITION BY f.spotify_user_id
                            ORDER BY f.played_at_utc
                        ) AS prev_ts
                    FROM gold.fato_scrobbles f
                    INNER JOIN gold.dim_tempo t ON t.tempo_sk = f.tempo_sk
                    INNER JOIN gold.dim_musicas m ON m.musica_sk = f.musica_sk
                    WHERE 1=1 {date_filter}
                ),
                session_marks AS (
                    SELECT
                        *,
                        CASE
                            WHEN prev_ts IS NULL
                                 OR EXTRACT(EPOCH FROM (played_at_utc - prev_ts)) > 1800
                                THEN 1
                            ELSE 0
                        END AS is_new_session
                    FROM base
                ),
                sessions AS (
                    SELECT
                        sum(is_new_session) OVER (
                            PARTITION BY spotify_user_id
                            ORDER BY played_at_utc
                        ) AS session_id,
                        spotify_user_id,
                        played_at_utc,
                        dur_min
                    FROM session_marks
                ),
                session_durations AS (
                    SELECT
                        GREATEST(
                            EXTRACT(
                                EPOCH FROM (MAX(played_at_utc) - MIN(played_at_utc))
                            ) / 60.0,
                            SUM(dur_min)
                        ) AS sess_min
                    FROM sessions
                    GROUP BY spotify_user_id, session_id
                ),
                days AS (
                    SELECT DISTINCT data FROM base
                ),
                streaks AS (
                    SELECT COUNT(*) AS streak_len
                    FROM (
                        SELECT data - (ROW_NUMBER() OVER (ORDER BY data))::int AS grp
                        FROM days
                    ) s
                    GROUP BY grp
                )
                SELECT
                    (SELECT MIN(spotify_user_id) FROM base) AS username,
                    COUNT(*) AS total_scrobbles,
                    ROUND(COALESCE(SUM(dur_min), 0) / 60.0, 1) AS total_hours,
                    COUNT(DISTINCT artista_sk) AS unique_artists,
                    COUNT(DISTINCT musica_sk) AS unique_tracks,
                    ROUND(
                        100.0 * COUNT(*) FILTER (WHERE track_seq = 1) / NULLIF(COUNT(*), 0),
                        1
                    ) AS discovery_rate_pct,
                    (
                        SELECT ROUND(COALESCE(AVG(sess_min), 0)::numeric, 1)
                        FROM session_durations
                    ) AS avg_session_minutes,
                    (SELECT COALESCE(MAX(streak_len), 0) FROM streaks) AS longest_streak_days,
                    MODE() WITHIN GROUP (ORDER BY periodo_dia) AS peak_period,
                    MODE() WITHIN GROUP (ORDER BY primary_genre)
                        FILTER (WHERE primary_genre <> 'Unknown') AS top_genre
                FROM base
                """,
                tuple(params),
            )
            kpi_row = cur.fetchone()

            if not kpi_row or int(kpi_row[1] or 0) == 0:
                return get_demo_shelf_payload(period=period)

            # 2. Top Albums for the 3D Vinyl Shelf
            album_params = [*params, limit]
            cur.execute(
                f"""
                WITH track_plays AS (
                    SELECT
                        m.album_name,
                        a.artist_name,
                        m.spotify_album_id,
                        m.album_image_url,
                        m.release_year,
                        m.release_decade,
                        m.primary_genre,
                        m.track_name,
                        m.duration_ms,
                        m.popularity,
                        COUNT(*) AS track_scrobbles,
                        MIN(f.played_at_utc) AS first_played_at,
                        MAX(f.played_at_utc) AS last_played_at
                    FROM gold.fato_scrobbles f
                    INNER JOIN gold.dim_musicas m ON m.musica_sk = f.musica_sk
                    INNER JOIN gold.dim_artistas a ON a.artista_sk = f.artista_sk
                    WHERE m.album_name <> 'Single / Desconhecido'
                    {date_filter}
                    GROUP BY
                        m.album_name, a.artist_name, m.spotify_album_id,
                        m.album_image_url, m.release_year, m.release_decade,
                        m.primary_genre, m.track_name, m.duration_ms, m.popularity
                ),
                album_summary AS (
                    SELECT
                        album_name,
                        artist_name,
                        MAX(spotify_album_id) AS spotify_album_id,
                        MAX(album_image_url) AS album_image_url,
                        MAX(release_year) AS release_year,
                        MAX(release_decade) AS release_decade,
                        COALESCE(
                            MODE() WITHIN GROUP (ORDER BY primary_genre)
                                FILTER (WHERE primary_genre <> 'Unknown'),
                            'Unknown'
                        ) AS primary_genre,
                        SUM(track_scrobbles) AS total_scrobbles,
                        COUNT(DISTINCT track_name) AS unique_tracks_played,
                        ROUND(
                            COALESCE(
                                SUM(track_scrobbles * COALESCE(duration_ms, 210000)),
                                0
                            ) / 60000.0,
                            1
                        ) AS total_minutes,
                        ROUND(AVG(popularity)::numeric, 0) AS avg_popularity,
                        MIN(first_played_at) AS first_played_at,
                        MAX(last_played_at) AS last_played_at,
                        jsonb_agg(
                            jsonb_build_object(
                                'track_name', track_name,
                                'scrobbles', track_scrobbles,
                                'duration_ms', duration_ms
                            )
                            ORDER BY track_scrobbles DESC, track_name ASC
                        ) AS tracks
                    FROM track_plays
                    GROUP BY album_name, artist_name
                )
                SELECT
                    ROW_NUMBER() OVER (ORDER BY total_scrobbles DESC, total_minutes DESC)
                        AS shelf_rank,
                    album_name,
                    artist_name,
                    album_image_url,
                    release_year,
                    release_decade,
                    primary_genre,
                    total_scrobbles,
                    unique_tracks_played,
                    total_minutes,
                    avg_popularity,
                    first_played_at,
                    last_played_at,
                    tracks
                FROM album_summary
                ORDER BY total_scrobbles DESC, total_minutes DESC
                LIMIT %s
                """,
                tuple(album_params),
            )
            album_rows = cur.fetchall()

    except (psycopg.Error, OSError) as exc:
        logger.warning("gold_shelf_fallback_to_demo", error=str(exc))
        return get_demo_shelf_payload(period=period)

    discovery_pct = float(kpi_row[5] or 0.0)
    peak_period = str(kpi_row[8] or "Noite")
    top_genre = str(kpi_row[9] or "Unknown")

    albums = [
        {
            "id": f"gold-{int(row[0])}-{row[1][:18]}",
            "shelf_rank": int(row[0]),
            "album_name": str(row[1]),
            "artist_name": str(row[2]),
            "cover_url": row[3],
            "spine_color": deterministic_spine_color(f"{row[2]}|{row[1]}"),
            "release_year": int(row[4]) if row[4] is not None else None,
            "release_decade": row[5],
            "primary_genre": str(row[6] or "Unknown"),
            "total_scrobbles": int(row[7]),
            "unique_tracks_played": int(row[8]),
            "total_minutes": float(row[9] or 0.0),
            "avg_popularity": int(row[10]) if row[10] is not None else None,
            "first_played_at": row[11].isoformat() if row[11] else None,
            "last_played_at": row[12].isoformat() if row[12] else None,
            "tracks": list(row[13] or [])[:8],
        }
        for row in album_rows
    ]

    return {
        "mode": "warehouse",
        "notice": None,
        "username": str(kpi_row[0] or "owner"),
        "period": period,
        "stats": {
            "total_scrobbles": int(kpi_row[1]),
            "total_hours": float(kpi_row[2] or 0.0),
            "unique_artists": int(kpi_row[3]),
            "unique_tracks": int(kpi_row[4]),
            "discovery_rate_pct": discovery_pct,
            "avg_session_minutes": float(kpi_row[6] or 0.0),
            "longest_streak_days": int(kpi_row[7] or 0),
            "peak_period": peak_period,
            "top_genre": top_genre,
            "listener_archetype": _derive_archetype(discovery_pct, peak_period),
        },
        "albums": albums,
    }
