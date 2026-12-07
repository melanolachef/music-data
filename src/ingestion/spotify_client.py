"""Resilient Spotify Web API client supporting OAuth 2.0 Refresh Token & Client Credentials."""

from __future__ import annotations

import base64
import time
from collections.abc import Sequence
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

SPOTIFY_TOKEN_URL = "https://accounts.spotify.com/api/token"
SPOTIFY_API_BASE_URL = "https://api.spotify.com/v1"
RETRYABLE_HTTP_STATUS_CODES = frozenset({429, 500, 502, 503, 504})
MAX_IDS_PER_BATCH = 50


class SpotifyAPIError(Exception):
    """Non-retryable Spotify Web API error."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class SpotifyTransientError(SpotifyAPIError):
    """Transient Spotify API error (rate limit / 5xx) eligible for retry."""


class SpotifyClient:
    """HTTP client for Spotify Web API (user recently-played + batch tracks/artists)."""

    def __init__(
        self,
        client_id: str,
        client_secret: str,
        *,
        refresh_token: str | None = None,
        rate_limit_rps: float = 5.0,
        timeout_seconds: float = 30.0,
        http_client: httpx.Client | None = None,
    ) -> None:
        self._client_id = client_id
        self._client_secret = client_secret
        self._refresh_token = refresh_token
        self._min_interval = 1.0 / rate_limit_rps if rate_limit_rps > 0 else 0.0
        self._last_request_monotonic: float = 0.0

        self._access_token: str | None = None
        self._token_expires_at: float = 0.0

        self._owns_client = http_client is None
        self._client = http_client or httpx.Client(
            timeout=httpx.Timeout(timeout_seconds),
            headers={
                "User-Agent": "music-data-dw/0.2 (+https://github.com/melanolachef/music-data)"
            },
        )

    def close(self) -> None:
        """Close the underlying HTTP client if owned by this instance."""
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> SpotifyClient:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def _throttle(self) -> None:
        """Enforce minimum spacing between Spotify API calls."""
        if self._min_interval <= 0:
            return
        now = time.monotonic()
        elapsed = now - self._last_request_monotonic
        if elapsed < self._min_interval:
            time.sleep(self._min_interval - elapsed)
        self._last_request_monotonic = time.monotonic()

    def _ensure_access_token(self, *, force_refresh: bool = False) -> str:
        """Obtain or refresh an OAuth 2.0 bearer token (Refresh Token or Client Credentials)."""
        now = time.monotonic()
        if not force_refresh and self._access_token and now < (self._token_expires_at - 60.0):
            return self._access_token

        raw_creds = f"{self._client_id}:{self._client_secret}".encode()
        encoded_creds = base64.b64encode(raw_creds).decode("ascii")

        if self._refresh_token:
            form_data = {
                "grant_type": "refresh_token",
                "refresh_token": self._refresh_token,
            }
            flow_name = "refresh_token"
        else:
            form_data = {"grant_type": "client_credentials"}
            flow_name = "client_credentials"

        response = self._client.post(
            SPOTIFY_TOKEN_URL,
            data=form_data,
            headers={
                "Authorization": f"Basic {encoded_creds}",
                "Content-Type": "application/x-www-form-urlencoded",
            },
        )
        if response.status_code != 200:
            raise SpotifyAPIError(
                f"Falha ao autenticar no Spotify ({flow_name}, HTTP {response.status_code}): "
                f"{response.text[:300]}",
                status_code=response.status_code,
            )

        payload = response.json()
        self._access_token = str(payload["access_token"])
        # Spotify may rotate refresh tokens on refresh; adopt it for the session if returned
        if payload.get("refresh_token"):
            self._refresh_token = str(payload["refresh_token"])
        expires_in = int(payload.get("expires_in", 3600))
        self._token_expires_at = time.monotonic() + expires_in
        logger.debug("spotify_token_acquired", flow=flow_name, expires_in=expires_in)
        return self._access_token

    @retry(
        retry=retry_if_exception_type(
            (SpotifyTransientError, httpx.TransportError, httpx.TimeoutException)
        ),
        stop=stop_after_attempt(5),
        wait=wait_exponential_jitter(initial=1.0, max=30.0, jitter=1.0),
        before_sleep=before_sleep_log(logger, 30),  # WARNING
        reraise=True,
    )
    def _get(
        self,
        endpoint: str,
        params: dict[str, Any] | None = None,
        *,
        _retried_auth: bool = False,
    ) -> dict[str, Any]:
        """Perform an authenticated GET request against Spotify Web API."""
        token = self._ensure_access_token()
        self._throttle()

        url = f"{SPOTIFY_API_BASE_URL}/{endpoint.lstrip('/')}"
        response = self._client.get(
            url,
            params=params,
            headers={"Authorization": f"Bearer {token}"},
        )

        # Refresh token once on unexpected 401
        if response.status_code == 401 and not _retried_auth:
            logger.warning("spotify_token_rejected_refreshing")
            self._ensure_access_token(force_refresh=True)
            return self._get(endpoint, params=params, _retried_auth=True)

        # Respect Spotify's Retry-After header on 429 before triggering retry
        if response.status_code == 429:
            retry_after_raw = response.headers.get("Retry-After")
            if retry_after_raw and retry_after_raw.isdigit():
                sleep_seconds = min(int(retry_after_raw), 60)
                logger.warning("spotify_rate_limited", retry_after_seconds=sleep_seconds)
                time.sleep(sleep_seconds)
            raise SpotifyTransientError(
                "Spotify API rate limit atingido (HTTP 429)",
                status_code=429,
            )

        if response.status_code in RETRYABLE_HTTP_STATUS_CODES:
            raise SpotifyTransientError(
                f"Spotify API erro transitório HTTP {response.status_code} em {endpoint}",
                status_code=response.status_code,
            )

        if response.status_code >= 400:
            raise SpotifyAPIError(
                f"Spotify API erro HTTP {response.status_code} em {endpoint}: "
                f"{response.text[:300]}",
                status_code=response.status_code,
            )

        data: dict[str, Any] = response.json()
        return data

    def get_current_user(self) -> dict[str, Any]:
        """Fetch the authenticated Spotify user's profile via GET /v1/me."""
        if not self._refresh_token:
            raise SpotifyAPIError("GET /v1/me requer SPOTIFY_REFRESH_TOKEN configurado.")
        return self._get("me")

    def get_recently_played(
        self,
        *,
        after_ms: int | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """Fetch up to 50 recently played tracks via GET /v1/me/player/recently-played."""
        if not self._refresh_token:
            raise SpotifyAPIError(
                "GET /v1/me/player/recently-played requer SPOTIFY_REFRESH_TOKEN configurado."
            )
        params: dict[str, Any] = {"limit": max(1, min(limit, 50))}
        if after_ms is not None:
            params["after"] = after_ms
        payload = self._get("me/player/recently-played", params=params)
        items = payload.get("items") or []
        return [item for item in items if isinstance(item, dict)]

    def get_tracks_batch(self, track_ids: Sequence[str]) -> list[dict[str, Any]]:
        """Fetch official track metadata (album, 640px cover, duration, ISRC).

        Tries the batch endpoint (/tracks?ids=...) first and automatically falls back
        to single-resource lookups (/tracks/{id}) when restricted in Development Mode (HTTP 403).
        """
        unique_ids = list(dict.fromkeys(tid.strip() for tid in track_ids if tid and tid.strip()))
        if not unique_ids:
            return []

        results: list[dict[str, Any]] = []
        use_single = False
        for start in range(0, len(unique_ids), MAX_IDS_PER_BATCH):
            chunk = unique_ids[start : start + MAX_IDS_PER_BATCH]
            if not use_single:
                try:
                    payload = self._get("tracks", params={"ids": ",".join(chunk)})
                    tracks = payload.get("tracks") or []
                    results.extend(t for t in tracks if isinstance(t, dict) and t.get("id"))
                    continue
                except SpotifyAPIError as exc:
                    if exc.status_code != 403:
                        raise
                    logger.info("spotify_batch_tracks_403_fallback_single")
                    use_single = True

            for tid in chunk:
                try:
                    track = self._get(f"tracks/{tid}")
                    if isinstance(track, dict) and track.get("id"):
                        results.append(track)
                except SpotifyAPIError as exc:
                    if exc.status_code == 404:
                        continue
                    raise

        return results

    def get_artists_batch(self, artist_ids: Sequence[str]) -> list[dict[str, Any]]:
        """Fetch artist metadata (genres, followers, popularity, images).

        Tries the batch endpoint (/artists?ids=...) first and automatically falls back
        to single-resource lookups (/artists/{id}) when restricted in Development Mode (HTTP 403).
        """
        unique_ids = list(dict.fromkeys(aid.strip() for aid in artist_ids if aid and aid.strip()))
        if not unique_ids:
            return []

        results: list[dict[str, Any]] = []
        use_single = False
        for start in range(0, len(unique_ids), MAX_IDS_PER_BATCH):
            chunk = unique_ids[start : start + MAX_IDS_PER_BATCH]
            if not use_single:
                try:
                    payload = self._get("artists", params={"ids": ",".join(chunk)})
                    artists = payload.get("artists") or []
                    results.extend(a for a in artists if isinstance(a, dict) and a.get("id"))
                    continue
                except SpotifyAPIError as exc:
                    if exc.status_code != 403:
                        raise
                    logger.info("spotify_batch_artists_403_fallback_single")
                    use_single = True

            for aid in chunk:
                try:
                    artist = self._get(f"artists/{aid}")
                    if isinstance(artist, dict) and artist.get("id"):
                        results.append(artist)
                except SpotifyAPIError as exc:
                    if exc.status_code == 404:
                        continue
                    raise

        return results
