/**
 * Client-side parser for Spotify Extended Streaming History JSON exports
 * (`Streaming_History_Audio_*.json`). Runs 100% locally in the browser — zero OAuth,
 * zero server upload, full privacy for any portfolio visitor.
 */

import type { ShelfPayload, VinylAlbum } from "../types";

const SPINE_PALETTE = [
  "#8E3B2E",
  "#2F4858",
  "#5B6B4F",
  "#9E6B3B",
  "#4A3B52",
  "#354F52",
  "#7A4E3B",
  "#2E3A47",
  "#8A5A44",
  "#555B45",
  "#6B3A3A",
  "#3E4A59",
];

function spineColor(seed: string): string {
  let acc = 0;
  for (let i = 0; i < seed.length; i += 1) {
    acc += seed.charCodeAt(i) * (i + 1);
  }
  return SPINE_PALETTE[acc % SPINE_PALETTE.length];
}

interface RawSpotifyEntry {
  ts?: string;
  ms_played?: number;
  master_metadata_track_name?: string | null;
  master_metadata_album_artist_name?: string | null;
  master_metadata_album_album_name?: string | null;
  spotify_track_uri?: string | null;
}

export function parseSpotifyHistoryJson(rawText: string, fileName: string): ShelfPayload {
  const parsed: unknown = JSON.parse(rawText);
  if (!Array.isArray(parsed)) {
    throw new Error("O arquivo JSON precisa ser uma lista de reproduções do Spotify.");
  }

  const albumsMap = new Map<
    string,
    {
      album_name: string;
      artist_name: string;
      total_scrobbles: number;
      total_ms: number;
      tracks: Map<string, { scrobbles: number; total_ms: number }>;
      first_ts: string | null;
      last_ts: string | null;
    }
  >();

  const uniqueTracks = new Set<string>();
  const uniqueArtists = new Set<string>();
  const activeDays = new Set<string>();
  const periodCounts: Record<string, number> = {
    Madrugada: 0,
    Manhã: 0,
    Tarde: 0,
    Noite: 0,
  };

  let totalPlays = 0;
  let totalMs = 0;

  for (const item of parsed as RawSpotifyEntry[]) {
    const ms = Number(item.ms_played ?? 0);
    const track = item.master_metadata_track_name?.trim();
    const artist = item.master_metadata_album_artist_name?.trim();
    const album = item.master_metadata_album_album_name?.trim();
    if (!track || !artist || !album || ms < 30_000) continue;

    totalPlays += 1;
    totalMs += ms;
    uniqueTracks.add(`${artist.toLowerCase()}|${track.toLowerCase()}`);
    uniqueArtists.add(artist.toLowerCase());

    if (item.ts) {
      const dt = new Date(item.ts);
      if (!Number.isNaN(dt.getTime())) {
        activeDays.add(dt.toISOString().slice(0, 10));
        const hour = dt.getHours();
        if (hour < 6) periodCounts.Madrugada += 1;
        else if (hour < 12) periodCounts.Manhã += 1;
        else if (hour < 18) periodCounts.Tarde += 1;
        else periodCounts.Noite += 1;
      }
    }

    const albumKey = `${artist.toLowerCase()}|${album.toLowerCase()}`;
    let entry = albumsMap.get(albumKey);
    if (!entry) {
      entry = {
        album_name: album,
        artist_name: artist,
        total_scrobbles: 0,
        total_ms: 0,
        tracks: new Map(),
        first_ts: item.ts ?? null,
        last_ts: item.ts ?? null,
      };
      albumsMap.set(albumKey, entry);
    }

    entry.total_scrobbles += 1;
    entry.total_ms += ms;
    if (item.ts && (!entry.first_ts || item.ts < entry.first_ts)) entry.first_ts = item.ts;
    if (item.ts && (!entry.last_ts || item.ts > entry.last_ts)) entry.last_ts = item.ts;

    const existingTrack = entry.tracks.get(track) ?? { scrobbles: 0, total_ms: 0 };
    existingTrack.scrobbles += 1;
    existingTrack.total_ms += ms;
    entry.tracks.set(track, existingTrack);
  }

  if (totalPlays === 0) {
    throw new Error(
      "Nenhuma música válida encontrada. Envie um arquivo Streaming_History_Audio_*.json do Spotify."
    );
  }

  // Compute longest consecutive streak (Gaps & Islands)
  const sortedDays = Array.from(activeDays).sort();
  let longestStreak = 0;
  let currentStreak = 0;
  let prevDayMs: number | null = null;
  for (const dayStr of sortedDays) {
    const dayMs = Date.parse(`${dayStr}T00:00:00Z`);
    if (prevDayMs !== null && dayMs - prevDayMs === 86_400_000) {
      currentStreak += 1;
    } else {
      currentStreak = 1;
    }
    if (currentStreak > longestStreak) longestStreak = currentStreak;
    prevDayMs = dayMs;
  }

  const peakPeriod =
    Object.entries(periodCounts).sort((a, b) => b[1] - a[1])[0]?.[0] ?? "Noite";
  const discoveryPct = Number(((uniqueTracks.size / totalPlays) * 100).toFixed(1));

  const sortedAlbums = Array.from(albumsMap.values())
    .sort((a, b) => b.total_scrobbles - a.total_scrobbles || b.total_ms - a.total_ms)
    .slice(0, 16);

  const albums: VinylAlbum[] = sortedAlbums.map((alb, idx) => {
    const tracks = Array.from(alb.tracks.entries())
      .map(([track_name, meta]) => ({
        track_name,
        scrobbles: meta.scrobbles,
        duration_ms: Math.round(meta.total_ms / meta.scrobbles),
      }))
      .sort((a, b) => b.scrobbles - a.scrobbles)
      .slice(0, 6);

    return {
      id: `local-${idx + 1}-${alb.album_name.slice(0, 14)}`,
      shelf_rank: idx + 1,
      album_name: alb.album_name,
      artist_name: alb.artist_name,
      cover_url: null,
      spine_color: spineColor(`${alb.artist_name}|${alb.album_name}`),
      release_year: null,
      release_decade: null,
      primary_genre: "Spotify JSON",
      total_scrobbles: alb.total_scrobbles,
      total_minutes: Number((alb.total_ms / 60_000).toFixed(1)),
      unique_tracks_played: alb.tracks.size,
      avg_popularity: null,
      first_played_at: alb.first_ts,
      last_played_at: alb.last_ts,
      tracks,
    };
  });

  const archetype =
    peakPeriod === "Madrugada"
      ? "Coruja da Madrugada"
      : discoveryPct >= 55
        ? "Explorador Sonoro"
        : discoveryPct <= 25
          ? "Fiel aos Clássicos"
          : "Curador de Álbuns";

  return {
    mode: "local_json",
    notice: `Processado 100% no seu navegador a partir de ${fileName} (nenhum dado enviado ao servidor).`,
    username: fileName.replace(/\.json$/i, ""),
    period: "all",
    stats: {
      total_scrobbles: totalPlays,
      total_hours: Number((totalMs / 3_600_000).toFixed(1)),
      unique_artists: uniqueArtists.size,
      unique_tracks: uniqueTracks.size,
      discovery_rate_pct: discoveryPct,
      avg_session_minutes: null,
      longest_streak_days: longestStreak,
      peak_period: peakPeriod,
      top_genre: "Spotify History",
      listener_archetype: archetype,
    },
    albums,
  };
}
