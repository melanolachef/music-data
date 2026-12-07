"""Public ListenBrainz visitor service (100% free, open-source, no API key required)."""

from __future__ import annotations

import time
from collections import Counter
from datetime import UTC, datetime
from typing import Any

import httpx

from src.api.covers import resolve_albums_batch
from src.api.demo_data import deterministic_spine_color
from src.config.logging import get_logger

logger = get_logger(__name__)

LISTENBRAINZ_API_BASE = "https://api.listenbrainz.org/1"
COVER_ART_ARCHIVE_BASE = "https://coverartarchive.org/release"
LIVE_CACHE_TTL_SECONDS = 1_800  # 30 min

_lb_cache: dict[tuple[str, str, int], tuple[float, dict[str, Any]]] = {}

PERIOD_TO_LB_RANGE = {
    "7d": "week",
    "30d": "month",
    "90d": "quarter",
    "365d": "year",
    "all": "all_time",
}


class ListenBrainzError(Exception):
    """Error raised when fetching a public ListenBrainz profile fails."""

    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.status_code = status_code


def _derive_archetype(discovery_pct: float, peak_period: str) -> str:
    if peak_period == "Madrugada":
        return "Coruja da Madrugada"
    if discovery_pct >= 55.0:
        return "Explorador Sonoro"
    if discovery_pct <= 25.0:
        return "Fiel aos Clássicos"
    return "Curador de Álbuns"


def _build_caa_cover_url(caa_release_mbid: str | None, caa_id: int | str | None) -> str | None:
    if not caa_release_mbid or not caa_id:
        return None
    return f"{COVER_ART_ARCHIVE_BASE}/{caa_release_mbid}/{caa_id}-500.jpg"


def _compute_streak_days(sorted_iso_dates: list[str]) -> int:
    longest = 0
    current = 0
    prev_ord: int | None = None
    for iso in sorted_iso_dates:
        ord_day = datetime.fromisoformat(iso).toordinal()
        if prev_ord is not None and ord_day - prev_ord == 1:
            current += 1
        else:
            current = 1
        longest = max(longest, current)
        prev_ord = ord_day
    return longest


def fetch_listenbrainz_shelf(
    username: str,
    *,
    period: str = "all",
    limit: int = 16,
    http_client: httpx.Client | None = None,
) -> dict[str, Any]:
    """Fetch any public ListenBrainz user's top albums and telemetry for the 3D Vinyl Room."""
    clean_user = username.strip().lstrip("@")
    if not clean_user:
        raise ListenBrainzError("Informe um usuário público do ListenBrainz.", status_code=400)

    lb_range = PERIOD_TO_LB_RANGE.get(period, "all_time")
    cache_key = (clean_user.lower(), lb_range, limit)
    now = time.monotonic()

    cached = _lb_cache.get(cache_key)
    if cached and (now - cached[0]) < LIVE_CACHE_TTL_SECONDS:
        return cached[1]

    own_client = http_client is None
    client = http_client or httpx.Client(
        timeout=httpx.Timeout(12.0),
        headers={
            "User-Agent": "music-data-vinyl-room/1.0 (+https://github.com/melanolachef/music-data)"
        },
    )

    try:
        # 1. Precomputed top releases for the selected range
        stats_resp = client.get(
            f"{LISTENBRAINZ_API_BASE}/stats/user/{clean_user}/releases",
            params={"range": lb_range, "count": limit},
        )
        if stats_resp.status_code == 404:
            raise ListenBrainzError(
                f"Usuário @{clean_user} não encontrado no ListenBrainz.",
                status_code=404,
            )
        if stats_resp.status_code not in {200, 204}:
            raise ListenBrainzError(
                f"ListenBrainz retornou HTTP {stats_resp.status_code} ao consultar @{clean_user}.",
                status_code=502,
            )

        releases: list[dict[str, Any]] = (
            stats_resp.json().get("payload", {}).get("releases") or []
            if stats_resp.status_code == 200
            else []
        )

        # 2. Recent listens (100) for tracklists, discovery rate, peak period & 204 fallback
        listens_resp = client.get(
            f"{LISTENBRAINZ_API_BASE}/user/{clean_user}/listens",
            params={"count": 100},
        )
        if listens_resp.status_code == 404:
            raise ListenBrainzError(
                f"Usuário @{clean_user} não encontrado no ListenBrainz.",
                status_code=404,
            )
        listens: list[dict[str, Any]] = (
            listens_resp.json().get("payload", {}).get("listens") or []
            if listens_resp.status_code == 200
            else []
        )
    except httpx.HTTPError as exc:
        raise ListenBrainzError(
            f"Erro ao conectar ao ListenBrainz: {exc}", status_code=502
        ) from exc
    finally:
        if own_client:
            client.close()

    # Aggregate recent listens for per-album tracklists & telemetry
    tracks_by_album: dict[tuple[str, str], Counter[str]] = {}
    recent_album_counts: Counter[tuple[str, str]] = Counter()
    recent_album_caa: dict[tuple[str, str], tuple[str | None, int | str | None]] = {}
    unique_recent_tracks: set[tuple[str, str]] = set()
    active_days: set[str] = set()
    period_counts: Counter[str] = Counter()

    for listen in listens:
        meta = listen.get("track_metadata") or {}
        artist = str(meta.get("artist_name") or "").strip()
        track = str(meta.get("track_name") or "").strip()
        album = str(meta.get("release_name") or "").strip()
        mbid_map = meta.get("mbid_mapping") or {}

        if artist and track:
            unique_recent_tracks.add((artist.lower(), track.lower()))
        if artist and album:
            alb_key = (artist.lower(), album.lower())
            recent_album_counts[(artist, album)] += 1
            if alb_key not in recent_album_caa and mbid_map.get("caa_release_mbid"):
                recent_album_caa[alb_key] = (
                    mbid_map.get("caa_release_mbid"),
                    mbid_map.get("caa_id"),
                )
            if track:
                tracks_by_album.setdefault(alb_key, Counter())[track] += 1

        ts = listen.get("listened_at")
        if ts is not None:
            dt = datetime.fromtimestamp(int(ts), tz=UTC)
            active_days.add(dt.date().isoformat())
            hour = (dt.hour - 3) % 24  # BRT approximation for Brazilian showcase
            if hour < 6:
                period_counts["Madrugada"] += 1
            elif hour < 12:
                period_counts["Manhã"] += 1
            elif hour < 18:
                period_counts["Tarde"] += 1
            else:
                period_counts["Noite"] += 1

    # Fallback: if ListenBrainz stats returned 204 (new account), build shelf from recent listens
    if not releases and recent_album_counts:
        for (artist, album), count in recent_album_counts.most_common(limit):
            caa_rel, caa_id = recent_album_caa.get((artist.lower(), album.lower()), (None, None))
            releases.append(
                {
                    "artist_name": artist,
                    "release_name": album,
                    "listen_count": count,
                    "caa_release_mbid": caa_rel,
                    "caa_id": caa_id,
                }
            )

    if not releases:
        raise ListenBrainzError(
            f"Nenhum álbum encontrado para @{clean_user} no ListenBrainz neste período.",
            status_code=404,
        )

    # Enrich release year, genre, and missing covers in parallel via public iTunes Search API
    pairs = [
        (str(r.get("artist_name") or "").strip(), str(r.get("release_name") or "").strip())
        for r in releases[:limit]
    ]
    itunes_meta = resolve_albums_batch(pairs)

    albums: list[dict[str, Any]] = []
    total_plays = 0
    genre_counter: Counter[str] = Counter()

    for rank, rel in enumerate(releases[:limit], start=1):
        artist_name = str(rel.get("artist_name") or "").strip()
        album_name = str(rel.get("release_name") or "").strip()
        play_count = int(rel.get("listen_count") or 0)
        total_plays += play_count

        caa_cover = _build_caa_cover_url(rel.get("caa_release_mbid"), rel.get("caa_id"))
        extra = itunes_meta.get((artist_name, album_name))
        cover_url = (extra.cover_url if extra and extra.cover_url else None) or caa_cover
        release_year = extra.release_year if extra else None
        primary_genre = extra.primary_genre if extra and extra.primary_genre else "ListenBrainz"
        if primary_genre != "ListenBrainz":
            genre_counter[primary_genre] += play_count

        alb_key = (artist_name.lower(), album_name.lower())
        track_counter = tracks_by_album.get(alb_key)
        tracks = (
            [
                {"track_name": name, "scrobbles": cnt, "duration_ms": None}
                for name, cnt in track_counter.most_common(6)
            ]
            if track_counter
            else []
        )

        albums.append(
            {
                "id": f"lb-{clean_user}-{rank}-{album_name[:14]}",
                "shelf_rank": rank,
                "album_name": album_name,
                "artist_name": artist_name,
                "cover_url": cover_url,
                "spine_color": deterministic_spine_color(f"{artist_name}|{album_name}"),
                "release_year": release_year,
                "release_decade": f"{(release_year // 10) * 10}s" if release_year else None,
                "primary_genre": primary_genre,
                "total_scrobbles": play_count,
                "unique_tracks_played": len(tracks) or max(1, min(12, play_count)),
                "total_minutes": round(play_count * 3.6, 1),
                "avg_popularity": None,
                "first_played_at": None,
                "last_played_at": None,
                "tracks": tracks,
            }
        )

    sample_len = max(1, len(listens))
    discovery_pct = round(100.0 * len(unique_recent_tracks) / sample_len, 1) if listens else 50.0
    peak_period = period_counts.most_common(1)[0][0] if period_counts else "Noite"
    streak_days = _compute_streak_days(sorted(active_days)) if active_days else None
    top_genre = genre_counter.most_common(1)[0][0] if genre_counter else "ListenBrainz"

    result = {
        "mode": "listenbrainz",
        "notice": (
            f"Estante ao vivo de @{clean_user} via ListenBrainz (aberto e gratuito — "
            "conecte seu Spotify em listenbrainz.org para usar seu @ aqui)."
        ),
        "username": clean_user,
        "period": period,
        "stats": {
            "total_scrobbles": total_plays,
            "total_hours": round((total_plays * 3.6) / 60.0, 1),
            "unique_artists": len({a["artist_name"].lower() for a in albums}),
            "unique_tracks": len(unique_recent_tracks),
            "discovery_rate_pct": discovery_pct,
            "avg_session_minutes": None,
            "longest_streak_days": streak_days,
            "peak_period": peak_period,
            "top_genre": top_genre,
            "listener_archetype": _derive_archetype(discovery_pct, peak_period),
        },
        "albums": albums,
    }
    _lb_cache[cache_key] = (now, result)
    return result
