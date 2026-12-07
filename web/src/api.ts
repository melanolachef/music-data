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
