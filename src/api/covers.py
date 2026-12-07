"""Free public album cover & metadata resolver using the iTunes Search API (no key required)."""

from __future__ import annotations

import re
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any

import httpx

from src.config.logging import get_logger

logger = get_logger(__name__)

ITUNES_SEARCH_URL = "https://itunes.apple.com/search"
COVER_CACHE_TTL_SECONDS = 86_400  # 24h
MAX_CACHE_ENTRIES = 2_000


@dataclass(frozen=True, slots=True)
class AlbumCoverMeta:
    """Resolved public album artwork and editorial metadata."""

    cover_url: str | None = None
    release_year: int | None = None
    primary_genre: str | None = None


_cover_cache: dict[tuple[str, str], tuple[float, AlbumCoverMeta]] = {}


def _norm(text: str) -> str:
    stripped = unicodedata.normalize("NFKD", text)
    ascii_ish = "".join(ch for ch in stripped if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9\s]", " ", ascii_ish.lower()).strip()


def _token_overlap(a: str, b: str) -> float:
    ta = set(_norm(a).split())
    tb = set(_norm(b).split())
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / min(len(ta), len(tb))


def _upgrade_artwork_url(raw_url: str | None) -> str | None:
    if not raw_url:
        return None
    return re.sub(r"\d+x\d+bb", "600x600bb", raw_url)


def _extract_year(release_date: str | None) -> int | None:
    if not release_date or len(release_date) < 4:
        return None
    year_str = release_date[:4]
    if year_str.isdigit():
        year = int(year_str)
        if 1900 <= year <= 2100:
            return year
    return None


def resolve_album_cover(
    artist_name: str,
    album_name: str,
    *,
    http_client: httpx.Client | None = None,
) -> AlbumCoverMeta:
    """Look up high-res (600x600) album artwork, year, and genre via the public iTunes API."""
    clean_artist = artist_name.strip()
    clean_album = album_name.strip()
    if not clean_artist or not clean_album:
        return AlbumCoverMeta()

    cache_key = (_norm(clean_artist), _norm(clean_album))
    now = time.monotonic()
    cached = _cover_cache.get(cache_key)
    if cached and (now - cached[0]) < COVER_CACHE_TTL_SECONDS:
        return cached[1]

    own_client = http_client is None
    client = http_client or httpx.Client(timeout=httpx.Timeout(6.0))

    meta = AlbumCoverMeta()
    try:
        resp = client.get(
            ITUNES_SEARCH_URL,
            params={
                "term": f"{clean_artist} {clean_album}",
                "entity": "album",
                "limit": 4,
            },
        )
        if resp.status_code == 200:
            results = resp.json().get("results") or []
            best_score = 0.0
            best_item: dict[str, Any] | None = None
            for item in results:
                if not isinstance(item, dict):
                    continue
                art_ov = _token_overlap(clean_artist, str(item.get("artistName") or ""))
                alb_ov = _token_overlap(clean_album, str(item.get("collectionName") or ""))
                if art_ov < 0.4 or alb_ov < 0.4:
                    continue
                score = 0.55 * alb_ov + 0.45 * art_ov
                if score > best_score:
                    best_score = score
                    best_item = item

            if best_item is not None:
                meta = AlbumCoverMeta(
                    cover_url=_upgrade_artwork_url(best_item.get("artworkUrl100")),
                    release_year=_extract_year(best_item.get("releaseDate")),
                    primary_genre=(
                        str(best_item["primaryGenreName"]).strip()
                        if best_item.get("primaryGenreName")
                        else None
                    ),
                )
    except Exception as exc:
        logger.debug(
            "itunes_cover_lookup_failed", artist=clean_artist, album=clean_album, error=str(exc)
        )
    finally:
        if own_client:
            client.close()

    if len(_cover_cache) >= MAX_CACHE_ENTRIES:
        _cover_cache.clear()
    _cover_cache[cache_key] = (now, meta)
    return meta


def resolve_albums_batch(
    pairs: list[tuple[str, str]],
    *,
    max_workers: int = 6,
) -> dict[tuple[str, str], AlbumCoverMeta]:
    """Resolve up to 24 (artist, album) pairs concurrently using the public iTunes API."""
    unique_pairs = list(
        dict.fromkeys((a.strip(), b.strip()) for a, b in pairs if a.strip() and b.strip())
    )
    if not unique_pairs:
        return {}

    results: dict[tuple[str, str], AlbumCoverMeta] = {}
    with (
        httpx.Client(timeout=httpx.Timeout(6.0)) as shared_client,
        ThreadPoolExecutor(max_workers=min(max_workers, len(unique_pairs))) as pool,
    ):
        futures = {
            pair: pool.submit(resolve_album_cover, pair[0], pair[1], http_client=shared_client)
            for pair in unique_pairs
        }
        for pair, fut in futures.items():
            try:
                results[pair] = fut.result()
            except Exception:
                results[pair] = AlbumCoverMeta()

    return results
