import type { ShelfPayload } from "./types";

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? "";

export interface ResolvedCoverMeta {
  artist_name: string;
  album_name: string;
  cover_url: string | null;
  release_year: number | null;
  primary_genre: string | null;
}

export async function fetchWarehouseShelf(period = "all", limit = 16): Promise<ShelfPayload> {
  const res = await fetch(
    `${API_BASE}/api/warehouse/shelf?period=${encodeURIComponent(period)}&limit=${limit}`
  );
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Falha ao carregar o Data Warehouse." }));
    throw new Error(err.detail ?? "Falha ao carregar o Data Warehouse.");
  }
  return res.json();
}

export async function fetchListenBrainzShelf(
  username: string,
  period = "all",
  limit = 16
): Promise<ShelfPayload> {
  const clean = username.trim().replace(/^@/, "");
  const res = await fetch(
    `${API_BASE}/api/listenbrainz/${encodeURIComponent(clean)}?period=${encodeURIComponent(period)}&limit=${limit}`
  );
  if (!res.ok) {
    const err = await res
      .json()
      .catch(() => ({ detail: `Não foi possível consultar @${clean} no ListenBrainz.` }));
    throw new Error(err.detail ?? `Não foi possível consultar @${clean} no ListenBrainz.`);
  }
  return res.json();
}

export async function resolveAlbumCovers(
  albums: Array<{ artist_name: string; album_name: string }>
): Promise<ResolvedCoverMeta[]> {
  if (albums.length === 0) return [];
  const res = await fetch(`${API_BASE}/api/covers/resolve`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ albums: albums.slice(0, 24) }),
  });
  if (!res.ok) return [];
  const data = (await res.json()) as { results?: ResolvedCoverMeta[] };
  return data.results ?? [];
}
