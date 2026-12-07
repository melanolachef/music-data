"""Query services powering the 3D Vinyl Room from the Gold Star Schema and live @last.fm."""

from __future__ import annotations

import time
from collections import Counter
from typing import Any

import psycopg

from src.api.demo_data import deterministic_spine_color, get_demo_shelf_payload
from src.config.logging import get_logger
from src.config.settings import Settings
from src.db.postgres import get_connection
from src.ingestion.lastfm_client import LastFmAPIError, LastFmClient

logger = get_logger(__name__)

# Last.fm's generic grey star placeholder hash (skip so we can fallback cleanly)
LASTFM_PLACEHOLDER_HASH = "2a96cbd8b46e442fc41c2b86b821562f"
LIVE_CACHE_TTL_SECONDS = 1800  # 30 min cache for public @last.fm lookups

_live_cache: dict[tuple[str, str, int], tuple[float, dict[str, Any]]] = {}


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
                        f.lastfm_username,
                        f.musica_sk,
                        f.artista_sk,
                        f.played_at_utc,
                        f.periodo_dia,
                        coalesce(f.duration_minutes, 3.5) AS dur_min,
                        t.data,
                        m.primary_genre,
                        row_number() OVER (
                            PARTITION BY f.lastfm_username, f.musica_sk
                            ORDER BY f.played_at_utc
                        ) AS track_seq,
                        lag(f.played_at_utc) OVER (
                            PARTITION BY f.lastfm_username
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
                            PARTITION BY lastfm_username
                            ORDER BY played_at_utc
                        ) AS session_id,
                        lastfm_username,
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
                    GROUP BY lastfm_username, session_id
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
                    (SELECT MIN(lastfm_username) FROM base) AS username,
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
        "username": str(kpi_row[0] or settings.lastfm_username or "owner"),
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


def _extract_lastfm_cover(images: list[dict[str, Any]] | None) -> str | None:
    if not images:
        return None
    for size in ("extralarge", "large", "medium"):
        for img in images:
            if img.get("size") == size:
                url = str(img.get("#text") or "").strip()
                if url and LASTFM_PLACEHOLDER_HASH not in url:
                    return url
    return None


def _lookup_cached_album_metadata(
    settings: Settings,
    album_pairs: list[tuple[str, str]],
) -> dict[tuple[str, str], dict[str, Any]]:
    """Reuse Spotify covers/release years already cached in our Gold/Bronze Postgres tables."""
    if not album_pairs:
        return {}
    try:
        with get_connection(settings.database_url) as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    LOWER(TRIM(artist_name)) AS a_norm,
                    LOWER(TRIM(album_name)) AS alb_norm,
                    MAX(album_image_url) AS cover_url,
                    MAX(release_year) AS release_year,
                    MAX(primary_genre) AS primary_genre,
                    ROUND(AVG(popularity)::numeric, 0) AS avg_pop
                FROM gold.dim_musicas
                WHERE album_image_url IS NOT NULL
                GROUP BY 1, 2
                """
            )
            return {
                (str(r[0]), str(r[1])): {
                    "cover_url": r[2],
                    "release_year": int(r[3]) if r[3] is not None else None,
                    "primary_genre": r[4],
                    "avg_popularity": int(r[5]) if r[5] is not None else None,
                }
                for r in cur.fetchall()
            }
    except (psycopg.Error, OSError):
        return {}


def fetch_live_lastfm_shelf(
    settings: Settings,
    username: str,
    *,
    period: str = "3month",
    limit: int = 16,
) -> dict[str, Any]:
    """Build a live 3D vinyl shelf for any public Last.fm @username (cached 30 min)."""
    clean_user = username.strip().lstrip("@")
    cache_key = (clean_user.lower(), period, limit)
    now = time.monotonic()

    cached = _live_cache.get(cache_key)
    if cached and (now - cached[0]) < LIVE_CACHE_TTL_SECONDS:
        return cached[1]

    if not settings.lastfm_api_key or settings.lastfm_api_key == "your_lastfm_api_key_here":
        raise ValueError(
            "LASTFM_API_KEY não configurada no servidor. "
            "Configure o .env para habilitar o modo @ao-vivo."
        )

    with LastFmClient(
        api_key=settings.lastfm_api_key,
        rate_limit_rps=settings.lastfm_rate_limit_rps,
    ) as client:
        top_albums_raw = client.get_user_top_albums(clean_user, period=period, limit=limit)
        recent_page = client.get_recent_tracks_page(clean_user, page=1, limit=100)

    if not top_albums_raw:
        raise LastFmAPIError(
            f"Nenhum álbum encontrado para @{clean_user} neste período.",
            code=6,
        )

    # Index recent tracks by album to enrich tracklists & compute quick listening telemetry
    tracks_by_album: dict[tuple[str, str], Counter[str]] = {}
    unique_recent_tracks: set[tuple[str, str]] = set()
    recent_artists: set[str] = set()
    for raw in recent_page.tracks:
        artist_txt = str((raw.get("artist") or {}).get("#text") or "").strip()
        track_txt = str(raw.get("name") or "").strip()
        album_txt = str((raw.get("album") or {}).get("#text") or "").strip()
        if artist_txt and track_txt:
            unique_recent_tracks.add((artist_txt.lower(), track_txt.lower()))
            recent_artists.add(artist_txt.lower())
        if artist_txt and album_txt and track_txt:
            key = (artist_txt.lower(), album_txt.lower())
            tracks_by_album.setdefault(key, Counter())[track_txt] += 1

    album_pairs = [
        (
            str((a.get("artist") or {}).get("name") or "").strip().lower(),
            str(a.get("name") or "").strip().lower(),
        )
        for a in top_albums_raw
    ]
    cached_meta = _lookup_cached_album_metadata(settings, album_pairs)

    albums: list[dict[str, Any]] = []
    total_plays = 0
    for rank, raw in enumerate(top_albums_raw, start=1):
        album_name = str(raw.get("name") or "").strip()
        artist_name = str((raw.get("artist") or {}).get("name") or "").strip()
        playcount = int(raw.get("playcount") or 0)
        total_plays += playcount

        key = (artist_name.lower(), album_name.lower())
        meta = cached_meta.get(key, {})
        cover_url = meta.get("cover_url") or _extract_lastfm_cover(raw.get("image"))

        recent_album_tracks = tracks_by_album.get(key)
        track_list = (
            [
                {"track_name": name, "scrobbles": cnt, "duration_ms": None}
                for name, cnt in recent_album_tracks.most_common(6)
            ]
            if recent_album_tracks
            else []
        )

        albums.append(
            {
                "id": f"live-{clean_user}-{rank}",
                "shelf_rank": rank,
                "album_name": album_name,
                "artist_name": artist_name,
                "cover_url": cover_url,
                "spine_color": deterministic_spine_color(f"{artist_name}|{album_name}"),
                "release_year": meta.get("release_year"),
                "release_decade": (
                    f"{(meta['release_year'] // 10) * 10}s" if meta.get("release_year") else None
                ),
                "primary_genre": meta.get("primary_genre") or "Last.fm Live",
                "total_scrobbles": playcount,
                "unique_tracks_played": len(track_list) or max(1, min(12, playcount)),
                "total_minutes": round(playcount * 3.6, 1),
                "avg_popularity": meta.get("avg_popularity"),
                "first_played_at": None,
                "last_played_at": None,
                "tracks": track_list,
            }
        )

    sample_len = max(1, len(recent_page.tracks))
    discovery_pct = round(100.0 * len(unique_recent_tracks) / sample_len, 1)

    result = {
        "mode": "live",
        "notice": None,
        "username": clean_user,
        "period": period,
        "stats": {
            "total_scrobbles": total_plays,
            "total_hours": round((total_plays * 3.6) / 60.0, 1),
            "unique_artists": len({a["artist_name"].lower() for a in albums}),
            "unique_tracks": len(unique_recent_tracks),
            "discovery_rate_pct": discovery_pct,
            "avg_session_minutes": None,
            "longest_streak_days": None,
            "peak_period": "Live",
            "top_genre": albums[0]["primary_genre"] if albums else "Unknown",
            "listener_archetype": _derive_archetype(discovery_pct, "Noite"),
        },
        "albums": albums,
    }
    _live_cache[cache_key] = (now, result)
    return result
