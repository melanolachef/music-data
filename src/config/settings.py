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

    # Last.fm API
    lastfm_api_key: str = Field(default="", description="Last.fm API key.")
    lastfm_username: str = Field(default="", description="Target Last.fm username.")
    lastfm_rate_limit_rps: float = Field(
        default=4.0,
        gt=0,
        le=5.0,
        description="Maximum Last.fm API requests per second.",
    )
    lastfm_page_size: int = Field(
        default=200,
        ge=1,
        le=200,
        description="Number of tracks requested per page (max 200).",
    )
    lastfm_watermark_overlap_seconds: int = Field(
        default=60,
        ge=0,
        description="Safety overlap subtracted from last watermark timestamp.",
    )

    # Spotify API (Etapa 3)
    spotify_client_id: str = Field(default="", description="Spotify API client ID.")
    spotify_client_secret: str = Field(default="", description="Spotify API client secret.")
    spotify_min_match_score: float = Field(default=75.0, ge=0.0, le=100.0)
    spotify_rate_limit_rps: float = Field(default=5.0, gt=0.0, le=20.0)

    # Observability & runtime
    log_level: str = Field(default="INFO")
    log_format: str = Field(default="console", pattern="^(console|json)$")
    local_timezone: str = Field(default="America/Sao_Paulo")

    def require_lastfm_credentials(self) -> tuple[str, str]:
        """Validate that Last.fm credentials are configured before ingestion."""
        if not self.lastfm_api_key or self.lastfm_api_key == "your_lastfm_api_key_here":
            raise ValueError(
                "LASTFM_API_KEY não configurada. Defina-a no arquivo .env ou variável de ambiente."
            )
        if not self.lastfm_username or self.lastfm_username == "your_lastfm_username_here":
            raise ValueError(
                "LASTFM_USERNAME não configurado. Defina-o no arquivo .env ou variável de ambiente."
            )
        return self.lastfm_api_key, self.lastfm_username

    def require_spotify_credentials(self) -> tuple[str, str]:
        """Validate that Spotify Client Credentials are configured before enrichment."""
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


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
