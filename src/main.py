"""CLI entrypoint for the Music Habits Data Warehouse ingestion pipelines."""

from __future__ import annotations

import typer

from src.config.logging import configure_logging, get_logger
from src.config.settings import get_settings
from src.db.postgres import get_connection, init_bronze_schema
from src.ingestion.lastfm_client import LastFmClient
from src.ingestion.lastfm_scrobbles import run_lastfm_scrobbles_ingestion
from src.ingestion.lastfm_tags import run_lastfm_artist_tags_ingestion
from src.ingestion.spotify_client import SpotifyClient
from src.ingestion.spotify_enrichment import (
    run_spotify_artists_enrichment,
    run_spotify_tracks_enrichment,
)

app = typer.Typer(
    name="music-dw",
    help="Music Habits Data Warehouse — CLI de ingestão e utilitários Bronze.",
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


@app.command("ingest-lastfm")
def ingest_lastfm_cmd(
    full_refresh: bool = typer.Option(
        False,
        "--full-refresh",
        help="Ignora o watermark salvo e reprocessa todo o histórico (idempotente).",
    ),
    from_ts: int | None = typer.Option(
        None,
        "--from-ts",
        help="Timestamp Unix inicial customizado (sobrescreve o watermark).",
    ),
    max_pages: int | None = typer.Option(
        None,
        "--max-pages",
        min=1,
        help="Limita a quantidade de páginas processadas (útil para testes).",
    ),
) -> None:
    """Executa a ingestão incremental de scrobbles do Last.fm para bronze.lastfm_scrobbles."""
    _bootstrap()
    settings = get_settings()
    api_key, username = settings.require_lastfm_credentials()

    with (
        get_connection(settings.database_url) as conn,
        LastFmClient(api_key=api_key, rate_limit_rps=settings.lastfm_rate_limit_rps) as client,
    ):
        summary = run_lastfm_scrobbles_ingestion(
            conn=conn,
            client=client,
            username=username,
            page_size=settings.lastfm_page_size,
            overlap_seconds=settings.lastfm_watermark_overlap_seconds,
            from_ts_override=from_ts,
            full_refresh=full_refresh,
            max_pages=max_pages,
        )

    logger.info(
        "ingest_lastfm_finished",
        pages_fetched=summary.pages_fetched,
        extracted=summary.records_extracted,
        loaded=summary.records_loaded,
        now_playing_skipped=summary.now_playing_skipped,
        watermark_from=summary.watermark_from,
        watermark_to=summary.watermark_to,
    )


@app.command("ingest-tags")
def ingest_tags_cmd(
    limit: int | None = typer.Option(
        None,
        "--limit",
        min=1,
        help="Número máximo de artistas inéditos a consultar nesta execução.",
    ),
) -> None:
    """Enriquece artistas inéditos com tags de gênero via Last.fm (artist.getTopTags)."""
    _bootstrap()
    settings = get_settings()
    api_key, _ = settings.require_lastfm_credentials()

    with (
        get_connection(settings.database_url) as conn,
        LastFmClient(api_key=api_key, rate_limit_rps=settings.lastfm_rate_limit_rps) as client,
    ):
        summary = run_lastfm_artist_tags_ingestion(conn=conn, client=client, limit=limit)

    logger.info(
        "ingest_tags_finished",
        artists_pending=summary.artists_pending,
        artists_fetched=summary.artists_fetched,
        records_loaded=summary.records_loaded,
    )


@app.command("enrich-spotify")
def enrich_spotify_cmd(
    limit: int | None = typer.Option(
        None,
        "--limit",
        min=1,
        help="Número máximo de faixas inéditas a enriquecer nesta execução.",
    ),
    skip_artists: bool = typer.Option(
        False,
        "--skip-artists",
        help="Pula a etapa complementar de enriquecimento em lote de artistas.",
    ),
    retry_not_found_days: int | None = typer.Option(
        None,
        "--retry-not-found-days",
        min=1,
        help="Reprocessa faixas not_found/low_confidence mais antigas que N dias.",
    ),
) -> None:
    """Enriquece faixas (e artistas) inéditos via Spotify Web API na camada Bronze."""
    _bootstrap()
    settings = get_settings()
    client_id, client_secret = settings.require_spotify_credentials()

    with (
        get_connection(settings.database_url) as conn,
        SpotifyClient(
            client_id=client_id,
            client_secret=client_secret,
            rate_limit_rps=settings.spotify_rate_limit_rps,
        ) as client,
    ):
        tracks_summary = run_spotify_tracks_enrichment(
            conn=conn,
            client=client,
            limit=limit,
            min_match_score=settings.spotify_min_match_score,
            retry_not_found_after_days=retry_not_found_days,
        )
        logger.info(
            "enrich_spotify_tracks_finished",
            pending=tracks_summary.tracks_pending,
            processed=tracks_summary.tracks_processed,
            matched=tracks_summary.matched,
            low_confidence=tracks_summary.low_confidence,
            not_found=tracks_summary.not_found,
            errors=tracks_summary.errors,
            match_rate_pct=tracks_summary.match_rate_pct,
        )

        if not skip_artists:
            artists_summary = run_spotify_artists_enrichment(conn=conn, client=client)
            logger.info(
                "enrich_spotify_artists_finished",
                pending=artists_summary.artists_pending,
                loaded=artists_summary.artists_loaded,
            )


@app.command("run-all")
def run_all_cmd(
    tags_limit: int | None = typer.Option(
        None,
        "--tags-limit",
        min=1,
        help="Limite opcional de artistas novos para coleta de tags do Last.fm.",
    ),
    spotify_limit: int | None = typer.Option(
        None,
        "--spotify-limit",
        min=1,
        help="Limite opcional de faixas novas para enriquecimento no Spotify.",
    ),
) -> None:
    """Executa o pipeline completo de ingestão Bronze: Last.fm -> Tags -> Spotify."""
    _bootstrap()
    settings = get_settings()
    lfm_key, lfm_user = settings.require_lastfm_credentials()
    spt_id, spt_secret = settings.require_spotify_credentials()

    with get_connection(settings.database_url) as conn:
        init_bronze_schema(conn)

        with LastFmClient(api_key=lfm_key, rate_limit_rps=settings.lastfm_rate_limit_rps) as lfm:
            scrobbles_summary = run_lastfm_scrobbles_ingestion(
                conn=conn,
                client=lfm,
                username=lfm_user,
                page_size=settings.lastfm_page_size,
                overlap_seconds=settings.lastfm_watermark_overlap_seconds,
            )
            tags_summary = run_lastfm_artist_tags_ingestion(
                conn=conn,
                client=lfm,
                limit=tags_limit,
            )

        with SpotifyClient(
            client_id=spt_id,
            client_secret=spt_secret,
            rate_limit_rps=settings.spotify_rate_limit_rps,
        ) as spt:
            tracks_summary = run_spotify_tracks_enrichment(
                conn=conn,
                client=spt,
                limit=spotify_limit,
                min_match_score=settings.spotify_min_match_score,
            )
            artists_summary = run_spotify_artists_enrichment(conn=conn, client=spt)

    logger.info(
        "run_all_finished",
        scrobbles_loaded=scrobbles_summary.records_loaded,
        tags_loaded=tags_summary.records_loaded,
        spotify_tracks_matched=tracks_summary.matched,
        spotify_match_rate_pct=tracks_summary.match_rate_pct,
        spotify_artists_loaded=artists_summary.artists_loaded,
    )


if __name__ == "__main__":
    app()
