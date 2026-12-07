import type { ShelfPayload } from "./types";

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? "";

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

export async function fetchLiveShelf(
  username: string,
  period = "3month",
  limit = 14
): Promise<ShelfPayload> {
  const clean = username.trim().replace(/^@/, "");
  const res = await fetch(
    `${API_BASE}/api/live/${encodeURIComponent(clean)}?period=${encodeURIComponent(period)}&limit=${limit}`
  );
  if (!res.ok) {
    const err = await res
      .json()
      .catch(() => ({ detail: `Não foi possível consultar @${clean} no Last.fm.` }));
    throw new Error(err.detail ?? `Não foi possível consultar @${clean} no Last.fm.`);
  }
  return res.json();
}
