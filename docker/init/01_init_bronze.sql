-- =============================================================================
-- Music Habits Data Warehouse — Schemas Medallion & Camada Bronze
-- Script 100% idempotente (seguro para Docker init e para Neon via `init-db`)
-- =============================================================================

CREATE SCHEMA IF NOT EXISTS bronze;
CREATE SCHEMA IF NOT EXISTS silver;
CREATE SCHEMA IF NOT EXISTS gold;

-- -----------------------------------------------------------------------------
-- 1. bronze.lastfm_scrobbles
-- Histórico bruto de scrobbles concluídos (user.getRecentTracks)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS bronze.lastfm_scrobbles (
    scrobble_hash   VARCHAR(64) PRIMARY KEY,
    lastfm_username VARCHAR(100) NOT NULL,
    played_at_uts   BIGINT NOT NULL,
    played_at_utc   TIMESTAMPTZ NOT NULL,
    track_name      TEXT NOT NULL,
    track_mbid      VARCHAR(36),
    artist_name     TEXT NOT NULL,
    artist_mbid     VARCHAR(36),
    album_name      TEXT,
    album_mbid      VARCHAR(36),
    track_url       TEXT,
    raw_payload     JSONB NOT NULL,
    ingested_at     TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_lastfm_scrobbles_user_uts
    ON bronze.lastfm_scrobbles (lastfm_username, played_at_uts DESC);

CREATE INDEX IF NOT EXISTS idx_lastfm_scrobbles_artist_track
    ON bronze.lastfm_scrobbles (artist_name, track_name);

-- -----------------------------------------------------------------------------
-- 2. bronze.lastfm_tags
-- Tags comunitárias de gênero (artist.getTopTags / track.getTopTags)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS bronze.lastfm_tags (
    entity_type VARCHAR(10) NOT NULL CHECK (entity_type IN ('artist', 'track')),
    entity_key  VARCHAR(64) NOT NULL,
    artist_name TEXT NOT NULL,
    track_name  TEXT,
    top_tags    JSONB NOT NULL,
    raw_payload JSONB NOT NULL,
    fetched_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (entity_type, entity_key)
);

-- -----------------------------------------------------------------------------
-- 3. bronze.spotify_tracks_enrichment
-- Metadados de faixas enriquecidas + cache negativo (not_found / low_confidence)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS bronze.spotify_tracks_enrichment (
    lastfm_track_key             VARCHAR(64) PRIMARY KEY,
    lastfm_artist_name           TEXT NOT NULL,
    lastfm_track_name            TEXT NOT NULL,
    lastfm_album_name            TEXT,
    match_status                 VARCHAR(20) NOT NULL
        CHECK (match_status IN ('matched', 'not_found', 'low_confidence', 'error')),
    match_score                  NUMERIC(5, 2),
    match_method                 VARCHAR(30),
    spotify_track_id             VARCHAR(50),
    spotify_track_name           TEXT,
    spotify_artist_id            VARCHAR(50),
    spotify_artist_name          TEXT,
    spotify_album_id             VARCHAR(50),
    spotify_album_name           TEXT,
    album_image_url              TEXT,
    album_release_date           VARCHAR(20),
    album_release_date_precision VARCHAR(10),
    duration_ms                  INTEGER,
    popularity                   SMALLINT,
    explicit                     BOOLEAN,
    isrc                         VARCHAR(20),
    raw_payload                  JSONB,
    retry_count                  SMALLINT NOT NULL DEFAULT 0,
    enriched_at                  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_spotify_tracks_status
    ON bronze.spotify_tracks_enrichment (match_status);

CREATE INDEX IF NOT EXISTS idx_spotify_tracks_artist_id
    ON bronze.spotify_tracks_enrichment (spotify_artist_id)
    WHERE spotify_artist_id IS NOT NULL;

-- -----------------------------------------------------------------------------
-- 4. bronze.spotify_artists
-- Metadados complementares de artistas (seguidores, popularidade, gêneros)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS bronze.spotify_artists (
    spotify_artist_id VARCHAR(50) PRIMARY KEY,
    artist_name       TEXT NOT NULL,
    popularity        SMALLINT,
    followers         INTEGER,
    genres            JSONB NOT NULL DEFAULT '[]'::jsonb,
    artist_image_url  TEXT,
    raw_payload       JSONB NOT NULL,
    enriched_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Migrações idempotentes para bancos já inicializados
ALTER TABLE bronze.spotify_tracks_enrichment
    ADD COLUMN IF NOT EXISTS album_image_url TEXT;

ALTER TABLE bronze.spotify_artists
    ADD COLUMN IF NOT EXISTS artist_image_url TEXT;

-- -----------------------------------------------------------------------------
-- 5. bronze.pipeline_runs
-- Auditoria e observabilidade de cada execução do pipeline
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS bronze.pipeline_runs (
    run_id            UUID PRIMARY KEY,
    pipeline_name     VARCHAR(60) NOT NULL,
    started_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at       TIMESTAMPTZ,
    status            VARCHAR(20) NOT NULL CHECK (status IN ('running', 'success', 'failed')),
    records_extracted INTEGER NOT NULL DEFAULT 0,
    records_loaded    INTEGER NOT NULL DEFAULT 0,
    watermark_from    BIGINT,
    watermark_to      BIGINT,
    error_message     TEXT
);

CREATE INDEX IF NOT EXISTS idx_pipeline_runs_name_started
    ON bronze.pipeline_runs (pipeline_name, started_at DESC);
