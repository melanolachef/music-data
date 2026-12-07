-- =============================================================================
-- Music Habits Data Warehouse (100% Spotify) — Schemas Medallion & Camada Bronze
-- Script 100% idempotente (seguro para Docker init e para Neon via `init-db`)
-- =============================================================================

CREATE SCHEMA IF NOT EXISTS bronze;
CREATE SCHEMA IF NOT EXISTS silver;
CREATE SCHEMA IF NOT EXISTS gold;

-- -----------------------------------------------------------------------------
-- 1. bronze.spotify_plays
-- Histórico bruto de reproduções (API /me/player/recently-played + JSON histórico)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS bronze.spotify_plays (
    play_hash        VARCHAR(64) PRIMARY KEY,
    spotify_user_id  VARCHAR(100) NOT NULL,
    played_at_ms     BIGINT NOT NULL,
    played_at_utc    TIMESTAMPTZ NOT NULL,
    spotify_track_id VARCHAR(50) NOT NULL,
    ms_played        INTEGER,
    context_type     VARCHAR(30),
    context_uri      TEXT,
    source           VARCHAR(30) NOT NULL
        CHECK (source IN ('recently_played_api', 'extended_history_json')),
    raw_payload      JSONB NOT NULL,
    ingested_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_spotify_plays_user_ms
    ON bronze.spotify_plays (spotify_user_id, played_at_ms DESC);

CREATE INDEX IF NOT EXISTS idx_spotify_plays_track_id
    ON bronze.spotify_plays (spotify_track_id);

-- -----------------------------------------------------------------------------
-- 2. bronze.spotify_tracks
-- Catálogo oficial de faixas enriquecidas via Spotify (com capa 640x640)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS bronze.spotify_tracks (
    spotify_track_id             VARCHAR(50) PRIMARY KEY,
    track_name                   TEXT NOT NULL,
    spotify_artist_id            VARCHAR(50) NOT NULL,
    artist_name                  TEXT NOT NULL,
    spotify_album_id             VARCHAR(50),
    album_name                   TEXT,
    album_type                   VARCHAR(20),
    album_image_url              TEXT,
    album_release_date           VARCHAR(20),
    album_release_date_precision VARCHAR(10),
    duration_ms                  INTEGER,
    popularity                   SMALLINT,
    explicit                     BOOLEAN,
    isrc                         VARCHAR(20),
    track_number                 SMALLINT,
    disc_number                  SMALLINT,
    raw_payload                  JSONB NOT NULL,
    enriched_at                  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_spotify_tracks_artist_id
    ON bronze.spotify_tracks (spotify_artist_id);

-- -----------------------------------------------------------------------------
-- 3. bronze.spotify_artists
-- Metadados complementares de artistas em lotes de 50 (gêneros, seguidores, foto)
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

-- -----------------------------------------------------------------------------
-- 4. bronze.pipeline_runs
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
