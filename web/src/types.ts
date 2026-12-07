export interface AlbumTrack {
  track_name: string;
  scrobbles: number;
  duration_ms: number | null;
}

export interface VinylAlbum {
  id: string;
  shelf_rank: number;
  album_name: string;
  artist_name: string;
  cover_url: string | null;
  spine_color: string;
  release_year: number | null;
  release_decade: string | null;
  primary_genre: string;
  total_scrobbles: number;
  total_minutes: number;
  unique_tracks_played: number;
  avg_popularity: number | null;
  first_played_at: string | null;
  last_played_at: string | null;
  tracks: AlbumTrack[];
}

export interface WarehouseStats {
  total_scrobbles: number;
  total_hours: number;
  unique_artists: number;
  unique_tracks: number;
  discovery_rate_pct: number;
  avg_session_minutes: number | null;
  longest_streak_days: number | null;
  peak_period: string;
  top_genre: string;
  listener_archetype: string;
}

export interface ShelfPayload {
  mode: "warehouse" | "listenbrainz" | "local_json" | "demo";
  notice: string | null;
  username: string;
  period: string;
  stats: WarehouseStats;
  albums: VinylAlbum[];
}
