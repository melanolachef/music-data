"""CLI entrypoint for the Music Habits Data Warehouse (100% Spotify)."""

from __future__ import annotations

from pathlib import Path

import typer

from src.config.logging import configure_logging, get_logger
from src.config.settings import get_settings
from src.db.postgres import get_connection, init_bronze_schema
from src.ingestion.spotify_auth import run_interactive_oauth
from src.ingestion.spotify_client import SpotifyClient
from src.ingestion.spotify_history import run_spotify_history_import
from src.ingestion.spotify_plays import (
    run_spotify_metadata_enrichment,
    run_spotify_recently_played_ingestion,
)

app = typer.Typer(
    name="music-dw",
    help="Music Habits Data Warehouse (Spotify + PostgreSQL + dbt Core) — CLI.",
    no_args_is_help=True,
)
logger = get_logger(__name__)


def _bootstrap() -> None:
    settings = get_settings()
    configure_logging(log_level=settings.log_level, log_format=settings.log_format)


@app.command("init-db")
def init_db_cmd() -> None:
    """Cria os schemas (bronze, silver, gold) e tabelas Bronze de forma idempotente."""
    _bootstrap()
    settings = get_settings()
    with get_connection(settings.database_url) as conn:
        init_bronze_schema(conn)


@app.command("spotify-auth")
def spotify_auth_cmd() -> None:
    """Executa o fluxo OAuth 2.0 local uma única vez para gerar o SPOTIFY_REFRESH_TOKEN."""
    _bootstrap()
    settings = get_settings()
    client_id, client_secret = settings.require_spotify_app_credentials()

    refresh_token, user_id = run_interactive_oauth(
        client_id=client_id,
        client_secret=client_secret,
        redirect_uri=settings.spotify_redirect_uri,
    )
    print("\n" + "=" * 72)
    print(f"Autenticado com sucesso como: {user_id}")
    print("Cole a linha abaixo no seu arquivo .env (e nos Secrets do GitHub Actions):")
    print(f"\nSPOTIFY_REFRESH_TOKEN={refresh_token}\n")
    print("=" * 72)


@app.command("ingest-spotify")
def ingest_spotify_cmd(
    ignore_watermark: bool = typer.Option(
        False,
        "--ignore-watermark",
        help="Ignora o watermark salvo e busca as últimas 50 reproduções (idempotente).",
    ),
) -> None:
    """Ingere reproduções recentes (/me/player/recently-played) e enriquece faixas/artistas."""
    _bootstrap()
    settings = get_settings()
    cid, csecret, refresh = settings.require_spotify_user_credentials()

    with (
        get_connection(settings.database_url) as conn,
        SpotifyClient(
            client_id=cid,
            client_secret=csecret,
            refresh_token=refresh,
            rate_limit_rps=settings.spotify_rate_limit_rps,
        ) as client,
    ):
        summary = run_spotify_recently_played_ingestion(
            conn=conn,
            client=client,
            overlap_ms=settings.spotify_watermark_overlap_ms,
            ignore_watermark=ignore_watermark,
        )

    logger.info(
        "ingest_spotify_finished",
        user=summary.spotify_user_id,
        extracted=summary.plays_extracted,
        plays_loaded=summary.plays_loaded,
        tracks_upserted=summary.tracks_upserted,
        artists_loaded=summary.artists_loaded,
    )


@app.command("import-history")
def import_history_cmd(
    path: Path = typer.Argument(
        ...,
        exists=True,
        help="Arquivo JSON ou pasta contendo arquivos Streaming_History_Audio_*.json do Spotify.",
    ),
    user_id: str = typer.Option(
        "owner",
        "--user-id",
        help="ID do usuário Spotify (opcional; usa GET /v1/me se SPOTIFY_REFRESH_TOKEN existir).",
    ),
    min_seconds: int = typer.Option(
        30,
        "--min-seconds",
        min=0,
        help="Ignora reproduções menores que N segundos (padrão: 30s, remove skips).",
    ),
    enrich: bool = typer.Option(
        True,
        "--enrich/--no-enrich",
        help="Enriquece automaticamente faixas e artistas importados em lotes de 50 IDs.",
    ),
) -> None:
    """Importa arquivos JSON do Spotify Extended Streaming History para backfill histórico."""
    _bootstrap()
    settings = get_settings()

    json_files = sorted(path.glob("*.json")) if path.is_dir() else [path]
    if not json_files:
        raise typer.BadParameter(f"Nenhum arquivo .json encontrado em {path}")

    resolved_user_id = user_id
    with get_connection(settings.database_url) as conn:
        init_bronze_schema(conn)

        if user_id == "owner" and settings.spotify_refresh_token:
            try:
                cid, csecret, refresh = settings.require_spotify_user_credentials()
                with SpotifyClient(cid, csecret, refresh_token=refresh) as client:
                    resolved_user_id = str(client.get_current_user().get("id") or "owner")
            except Exception:
                pass

        summary = run_spotify_history_import(
            conn=conn,
            json_paths=json_files,
            spotify_user_id=resolved_user_id,
            min_ms_played=min_seconds * 1000,
        )
        logger.info(
            "import_history_finished",
            files=summary.files_processed,
            extracted=summary.records_extracted,
            loaded=summary.records_loaded,
            skipped=summary.skipped_non_music_or_short,
        )

        if enrich:
            cid, csecret = settings.require_spotify_app_credentials()
            with SpotifyClient(
                client_id=cid,
                client_secret=csecret,
                refresh_token=settings.spotify_refresh_token or None,
                rate_limit_rps=settings.spotify_rate_limit_rps,
            ) as client:
                meta = run_spotify_metadata_enrichment(conn=conn, client=client)
            logger.info(
                "import_history_enrichment_finished",
                tracks_loaded=meta.tracks_loaded,
                artists_loaded=meta.artists_loaded,
            )


@app.command("enrich-metadata")
def enrich_metadata_cmd(
    tracks_limit: int | None = typer.Option(None, "--tracks-limit", min=1),
    artists_limit: int | None = typer.Option(None, "--artists-limit", min=1),
) -> None:
    """Enriquece faixas e artistas pendentes na Bronze em lotes de 50 IDs."""
    _bootstrap()
    settings = get_settings()
    cid, csecret = settings.require_spotify_app_credentials()

    with (
        get_connection(settings.database_url) as conn,
        SpotifyClient(
            client_id=cid,
            client_secret=csecret,
            refresh_token=settings.spotify_refresh_token or None,
            rate_limit_rps=settings.spotify_rate_limit_rps,
        ) as client,
    ):
        meta = run_spotify_metadata_enrichment(
            conn=conn,
            client=client,
            tracks_limit=tracks_limit,
            artists_limit=artists_limit,
        )
    logger.info(
        "enrich_metadata_finished",
        tracks_pending=meta.tracks_pending,
        tracks_loaded=meta.tracks_loaded,
        artists_pending=meta.artists_pending,
        artists_loaded=meta.artists_loaded,
    )


@app.command("run-all")
def run_all_cmd() -> None:
    """Pipeline completo Bronze: init-db -> recently-played incremental -> enriquecimento lote."""
    _bootstrap()
    settings = get_settings()
    cid, csecret, refresh = settings.require_spotify_user_credentials()

    with (
        get_connection(settings.database_url) as conn,
        SpotifyClient(
            client_id=cid,
            client_secret=csecret,
            refresh_token=refresh,
            rate_limit_rps=settings.spotify_rate_limit_rps,
        ) as client,
    ):
        init_bronze_schema(conn)
        summary = run_spotify_recently_played_ingestion(
            conn=conn,
            client=client,
            overlap_ms=settings.spotify_watermark_overlap_ms,
        )

    logger.info(
        "run_all_finished",
        user=summary.spotify_user_id,
        plays_loaded=summary.plays_loaded,
        tracks_upserted=summary.tracks_upserted,
        artists_loaded=summary.artists_loaded,
    )


if __name__ == "__main__":
    app()
