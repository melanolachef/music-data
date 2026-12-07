"""Application settings loaded from environment variables / .env file."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BRONZE_DDL_PATH = PROJECT_ROOT / "docker" / "init" / "01_init_bronze.sql"


class Settings(BaseSettings):
    """Typed runtime configuration validated via pydantic-settings."""

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # PostgreSQL (local Docker or Neon)
    database_url: str = Field(
        default="postgresql://music_user:music_pass@localhost:5433/music_dw",
        description="PostgreSQL connection URI.",
    )

    # Spotify Web API (OAuth 2.0)
    spotify_client_id: str = Field(default="", description="Spotify API client ID.")
    spotify_client_secret: str = Field(default="", description="Spotify API client secret.")
    spotify_refresh_token: str = Field(
        default="",
        description="Spotify OAuth 2.0 refresh token (generated via `make spotify-auth`).",
    )
    spotify_redirect_uri: str = Field(
        default="http://127.0.0.1:8888/callback",
        description="Loopback Redirect URI registered in Spotify Developer Dashboard.",
    )
    spotify_rate_limit_rps: float = Field(default=5.0, gt=0.0, le=20.0)
    spotify_watermark_overlap_ms: int = Field(
        default=60_000,
        ge=0,
        description="Safety overlap in milliseconds subtracted from last watermark.",
    )

    # Observability & runtime
    log_level: str = Field(default="INFO")
    log_format: str = Field(default="console", pattern="^(console|json)$")
    local_timezone: str = Field(default="America/Sao_Paulo")

    def require_spotify_app_credentials(self) -> tuple[str, str]:
        """Validate Client ID and Client Secret."""
        if not self.spotify_client_id or self.spotify_client_id == "your_spotify_client_id_here":
            raise ValueError(
                "SPOTIFY_CLIENT_ID não configurado. Defina-o no .env ou variável de ambiente."
            )
        if (
            not self.spotify_client_secret
            or self.spotify_client_secret == "your_spotify_client_secret_here"
        ):
            raise ValueError(
                "SPOTIFY_CLIENT_SECRET não configurado. Defina-o no .env ou variável de ambiente."
            )
        return self.spotify_client_id, self.spotify_client_secret

    def require_spotify_user_credentials(self) -> tuple[str, str, str]:
        """Validate Client ID, Client Secret, and Refresh Token for user endpoints."""
        client_id, client_secret = self.require_spotify_app_credentials()
        if (
            not self.spotify_refresh_token
            or self.spotify_refresh_token == "your_spotify_refresh_token_here"
        ):
            raise ValueError(
                "SPOTIFY_REFRESH_TOKEN não configurado. "
                "Execute `make spotify-auth` uma vez para gerar o token."
            )
        return client_id, client_secret, self.spotify_refresh_token


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
