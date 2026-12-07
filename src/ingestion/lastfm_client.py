"""Resilient Last.fm API client with rate limiting, retries, and pagination support."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

import httpx
from tenacity import (
    before_sleep_log,
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential_jitter,
)

from src.config.logging import get_logger

logger = get_logger(__name__)

LASTFM_BASE_URL = "https://ws.audioscrobbler.com/2.0/"

# Last.fm returns HTTP 200 even for API errors; these error codes are transient and retryable.
TRANSIENT_LASTFM_ERROR_CODES = frozenset({8, 11, 16, 29})
RETRYABLE_HTTP_STATUS_CODES = frozenset({429, 500, 502, 503, 504})


class LastFmAPIError(Exception):
    """Non-retryable Last.fm API error."""

    def __init__(self, message: str, code: int | None = None) -> None:
        super().__init__(message)
        self.code = code


class LastFmTransientError(LastFmAPIError):
    """Transient Last.fm API or network error eligible for retry."""


@dataclass(frozen=True, slots=True)
class RecentTracksPage:
    """Parsed response page from Last.fm user.getRecentTracks."""

    tracks: list[dict[str, Any]]
    page: int
    total_pages: int
    total_tracks: int


def _ensure_list(value: Any) -> list[dict[str, Any]]:
    """Normalize Last.fm XML-to-JSON quirk where a single item is returned as a dict."""
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        return [value]
    return []


class LastFmClient:
    """HTTP client for the Last.fm 2.0 Web API with rate-limiting and retry logic."""

    def __init__(
        self,
        api_key: str,
        rate_limit_rps: float = 4.0,
        timeout_seconds: float = 30.0,
        http_client: httpx.Client | None = None,
    ) -> None:
        self._api_key = api_key
        self._min_interval = 1.0 / rate_limit_rps if rate_limit_rps > 0 else 0.0
        self._last_request_monotonic: float = 0.0
        self._owns_client = http_client is None
        self._client = http_client or httpx.Client(
            timeout=httpx.Timeout(timeout_seconds),
            headers={
                "User-Agent": "music-data-dw/0.1 (+https://github.com/melanolachef/music-data)"
            },
        )

    def close(self) -> None:
        """Close the underlying HTTP client if owned by this instance."""
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> LastFmClient:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def _throttle(self) -> None:
        """Enforce minimum spacing between requests to respect Last.fm rate limits."""
        if self._min_interval <= 0:
            return
        now = time.monotonic()
        elapsed = now - self._last_request_monotonic
        if elapsed < self._min_interval:
            time.sleep(self._min_interval - elapsed)
        self._last_request_monotonic = time.monotonic()

    @retry(
        retry=retry_if_exception_type(
            (LastFmTransientError, httpx.TransportError, httpx.TimeoutException)
        ),
        stop=stop_after_attempt(5),
        wait=wait_exponential_jitter(initial=1.0, max=30.0, jitter=1.0),
        before_sleep=before_sleep_log(logger, 30),  # WARNING
        reraise=True,
    )
    def _request(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        """Execute a GET request against Last.fm API and validate response errors."""
        self._throttle()
        query_params = {
            "method": method,
            "api_key": self._api_key,
            "format": "json",
            **params,
        }
        response = self._client.get(LASTFM_BASE_URL, params=query_params)

        if response.status_code in RETRYABLE_HTTP_STATUS_CODES:
            raise LastFmTransientError(
                f"HTTP {response.status_code} ao chamar {method}",
                code=response.status_code,
            )

        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise LastFmAPIError(
                f"Erro HTTP {response.status_code} ao chamar {method}: {response.text[:300]}",
                code=response.status_code,
            ) from exc

        payload: dict[str, Any] = response.json()

        if "error" in payload:
            error_code = int(payload["error"])
            error_msg = str(payload.get("message", "Erro desconhecido da API Last.fm"))
            if error_code in TRANSIENT_LASTFM_ERROR_CODES:
                raise LastFmTransientError(
                    f"Last.fm erro transitório {error_code}: {error_msg}",
                    code=error_code,
                )
            raise LastFmAPIError(f"Last.fm erro {error_code}: {error_msg}", code=error_code)

        return payload

    def get_recent_tracks_page(
        self,
        username: str,
        *,
        page: int = 1,
        limit: int = 200,
        from_ts: int | None = None,
        to_ts: int | None = None,
    ) -> RecentTracksPage:
        """Fetch a single page of user.getRecentTracks."""
        params: dict[str, Any] = {
            "user": username,
            "page": page,
            "limit": limit,
        }
        if from_ts is not None:
            params["from"] = from_ts
        if to_ts is not None:
            params["to"] = to_ts

        payload = self._request("user.getRecentTracks", params)
        recent = payload.get("recenttracks", {})
        attr = recent.get("@attr", {})

        tracks = _ensure_list(recent.get("track"))
        current_page = int(attr.get("page", page))
        total_pages = int(attr.get("totalPages", 0))
        total_tracks = int(attr.get("total", len(tracks)))

        return RecentTracksPage(
            tracks=tracks,
            page=current_page,
            total_pages=total_pages,
            total_tracks=total_tracks,
        )

    def get_artist_top_tags(
        self, artist_name: str, limit: int = 10
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        """Fetch top community tags for an artist via artist.getTopTags.

        Returns empty tags cleanly when the artist is not found (Last.fm error 6).
        """
        try:
            payload = self._request(
                "artist.getTopTags",
                {"artist": artist_name, "autocorrect": 1},
            )
        except LastFmAPIError as exc:
            if exc.code == 6:  # Invalid parameters / artist not found
                logger.info("lastfm_artist_not_found_for_tags", artist=artist_name)
                return [], {"error": 6, "message": str(exc)}
            raise

        raw_tags = _ensure_list(payload.get("toptags", {}).get("tag"))
        cleaned_tags = [
            {
                "name": str(tag.get("name", "")).strip(),
                "count": int(tag.get("count", 0)),
                "url": tag.get("url"),
            }
            for tag in raw_tags[:limit]
            if tag.get("name")
        ]
        return cleaned_tags, payload

    def get_user_top_albums(
        self,
        username: str,
        *,
        period: str = "3month",
        limit: int = 16,
    ) -> list[dict[str, Any]]:
        """Fetch a public Last.fm user's top albums via user.getTopAlbums."""
        valid_periods = {"overall", "7day", "1month", "3month", "6month", "12month"}
        safe_period = period if period in valid_periods else "3month"
        payload = self._request(
            "user.getTopAlbums",
            {
                "user": username,
                "period": safe_period,
                "limit": max(1, min(limit, 50)),
            },
        )
        return _ensure_list(payload.get("topalbums", {}).get("album"))
