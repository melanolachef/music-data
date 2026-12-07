"""Batch backfill importer for Spotify Extended Streaming History JSON exports."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import psycopg

from src.config.logging import get_logger
from src.db.postgres import PlayRecord, track_pipeline_run, upsert_spotify_plays
from src.ingestion.spotify_plays import compute_play_hash, parse_iso_timestamp_to_utc

logger = get_logger(__name__)

SPOTIFY_TRACK_URI_PREFIX = "spotify:track:"


@dataclass(frozen=True, slots=True)
class HistoryImportSummary:
    """Result metrics of an Extended Streaming History JSON import."""

    files_processed: int
    records_extracted: int
    records_loaded: int
    skipped_non_music_or_short: int


def extract_track_id_from_uri(uri: str | None) -> str | None:
    """Extract the Spotify track ID from 'spotify:track:<id>' URIs (ignores episodes/local)."""
    if not uri or not uri.startswith(SPOTIFY_TRACK_URI_PREFIX):
        return None
    track_id = uri.removeprefix(SPOTIFY_TRACK_URI_PREFIX).strip()
    return track_id or None


def parse_extended_history_entry(
    entry: dict[str, Any],
    spotify_user_id: str,
    *,
    min_ms_played: int = 30_000,
) -> PlayRecord | None:
    """Parse one row of Spotify's Extended Streaming History JSON into a PlayRecord."""
    ts_raw = entry.get("ts")
    track_id = extract_track_id_from_uri(entry.get("spotify_track_uri"))
    ms_played = int(entry.get("ms_played") or 0)

    if not ts_raw or not track_id or ms_played < min_ms_played:
        return None

    played_at_utc, played_at_ms = parse_iso_timestamp_to_utc(str(ts_raw))

    return PlayRecord(
        play_hash=compute_play_hash(spotify_user_id, played_at_ms, track_id),
        spotify_user_id=spotify_user_id,
        played_at_ms=played_at_ms,
        played_at_utc=played_at_utc,
        spotify_track_id=track_id,
        ms_played=ms_played,
        context_type=entry.get("reason_start"),
        context_uri=None,
        source="extended_history_json",
        raw_payload=entry,
    )


def run_spotify_history_import(
    conn: psycopg.Connection[Any],
    json_paths: list[Path],
    *,
    spotify_user_id: str,
    min_ms_played: int = 30_000,
) -> HistoryImportSummary:
    """Import one or more Spotify Extended Streaming History JSON files idempotently."""
    with track_pipeline_run(conn, "spotify_extended_history_import") as metrics:
        total_extracted = 0
        total_loaded = 0
        total_skipped = 0
        min_ms: int | None = None
        max_ms: int | None = None

        for path in json_paths:
            raw_data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(raw_data, list):
                logger.warning("spotify_history_invalid_file", path=str(path))
                continue

            records: list[PlayRecord] = []
            for entry in raw_data:
                if not isinstance(entry, dict):
                    total_skipped += 1
                    continue
                rec = parse_extended_history_entry(
                    entry,
                    spotify_user_id,
                    min_ms_played=min_ms_played,
                )
                if rec is None:
                    total_skipped += 1
                else:
                    records.append(rec)

            total_extracted += len(records)
            if records:
                inserted = upsert_spotify_plays(conn, records)
                conn.commit()
                total_loaded += inserted
                file_min = min(r.played_at_ms for r in records)
                file_max = max(r.played_at_ms for r in records)
                min_ms = file_min if min_ms is None else min(min_ms, file_min)
                max_ms = file_max if max_ms is None else max(max_ms, file_max)
            else:
                inserted = 0

            logger.info(
                "spotify_history_file_imported",
                file=path.name,
                extracted=len(records),
                loaded=inserted,
            )

        metrics.records_extracted = total_extracted
        metrics.records_loaded = total_loaded
        metrics.watermark_from = min_ms
        metrics.watermark_to = max_ms

        return HistoryImportSummary(
            files_processed=len(json_paths),
            records_extracted=total_extracted,
            records_loaded=total_loaded,
            skipped_non_music_or_short=total_skipped,
        )
