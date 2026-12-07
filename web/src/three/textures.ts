import * as THREE from "three";
import type { VinylAlbum } from "../types";

/**
 * Texturas procedurais (sem assets externos).
 * Tudo é gerado uma única vez e cacheado — trocar de disco nunca recria o sulco
 * e o selo de cada álbum é desenhado só na primeira vez em que ele aparece.
 */

let grooveCache: { map: THREE.CanvasTexture; rough: THREE.CanvasTexture } | null = null;

export function getGrooveTextures() {
  if (grooveCache) return grooveCache;
  const size = 1024;
  const c = document.createElement("canvas");
  c.width = c.height = size;
  const ctx = c.getContext("2d")!;
  const r = size / 2;

  ctx.fillStyle = "#0c0b0b";
  ctx.fillRect(0, 0, size, size);

  // Sulcos: anéis finos com variação de brilho + "faixas" entre músicas
  const tracksBreaks = [0.47, 0.58, 0.68, 0.79, 0.88];
  for (let rad = r * 0.36; rad < r * 0.985; rad += 1.15) {
    const t = rad / r;
    const isGap = tracksBreaks.some((b) => Math.abs(t - b) < 0.006);
    const l = isGap ? 8 : 22 + Math.random() * 20;
    ctx.strokeStyle = `rgb(${l},${l},${l + 1})`;
    ctx.lineWidth = 0.7;
    ctx.beginPath();
    ctx.arc(r, r, rad, 0, Math.PI * 2);
    ctx.stroke();
  }
  // Borda lisa externa
  ctx.strokeStyle = "#1c1b1a";
  ctx.lineWidth = r * 0.02;
  ctx.beginPath();
  ctx.arc(r, r, r * 0.99, 0, Math.PI * 2);
  ctx.stroke();

  const map = new THREE.CanvasTexture(c);
  map.colorSpace = THREE.SRGBColorSpace;
  map.anisotropy = 8;

  // Roughness: gaps entre faixas mais lisos (refletem mais a luz)
  const rc = document.createElement("canvas");
  rc.width = rc.height = 512;
  const rctx = rc.getContext("2d")!;
  rctx.fillStyle = "rgb(120,120,120)";
  rctx.fillRect(0, 0, 512, 512);
  for (const b of tracksBreaks) {
    rctx.strokeStyle = "rgb(40,40,40)";
    rctx.lineWidth = 3;
    rctx.beginPath();
    rctx.arc(256, 256, b * 256, 0, Math.PI * 2);
    rctx.stroke();
  }
  const rough = new THREE.CanvasTexture(rc);

  grooveCache = { map, rough };
  return grooveCache;
}

const labelCache = new Map<string, THREE.CanvasTexture>();
const imageCache = new Map<string, Promise<HTMLImageElement | null>>();

function loadImage(url: string): Promise<HTMLImageElement | null> {
  const hit = imageCache.get(url);
  if (hit) return hit;
  const p = new Promise<HTMLImageElement | null>((resolve) => {
    const img = new Image();
    img.crossOrigin = "anonymous";
    img.decoding = "async";
    img.onload = () => resolve(img);
    img.onerror = () => resolve(null);
    img.src = url;
  });
  imageCache.set(url, p);
  return p;
}

function drawLabel(ctx: CanvasRenderingContext2D, album: VinylAlbum, img: HTMLImageElement | null) {
  const s = ctx.canvas.width;
  const r = s / 2;
  ctx.clearRect(0, 0, s, s);
  ctx.save();
  ctx.beginPath();
  ctx.arc(r, r, r, 0, Math.PI * 2);
  ctx.clip();

  if (img) {
    ctx.drawImage(img, 0, 0, s, s);
    // Leve vinheta para parecer papel impresso
    const g = ctx.createRadialGradient(r, r, r * 0.2, r, r, r);
    g.addColorStop(0, "rgba(0,0,0,0)");
    g.addColorStop(1, "rgba(0,0,0,0.28)");
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, s, s);
  } else {
    ctx.fillStyle = album.spine_color;
    ctx.fillRect(0, 0, s, s);
    ctx.fillStyle = "rgba(255,248,238,0.94)";
    ctx.textAlign = "center";
    ctx.font = `600 ${s * 0.07}px "Plus Jakarta Sans", sans-serif`;
    ctx.fillText(truncate(album.album_name, 22), r, r - s * 0.13);
    ctx.font = `500 ${s * 0.05}px "JetBrains Mono", monospace`;
    ctx.fillStyle = "rgba(255,248,238,0.7)";
    ctx.fillText(truncate(album.artist_name.toUpperCase(), 26), r, r + s * 0.2);
    ctx.fillText(album.release_year ? String(album.release_year) : "LP", r, r + s * 0.29);
  }
  // Anel interno do selo
  ctx.strokeStyle = "rgba(0,0,0,0.35)";
  ctx.lineWidth = s * 0.012;
  ctx.beginPath();
  ctx.arc(r, r, r * 0.98, 0, Math.PI * 2);
  ctx.stroke();
  ctx.restore();
}

function truncate(t: string, n: number) {
  return t.length > n ? `${t.slice(0, n - 1)}…` : t;
}

/** Retorna imediatamente uma textura (fallback) e a atualiza quando a capa carregar. */
export function getLabelTexture(album: VinylAlbum, onUpdate: () => void): THREE.CanvasTexture {
  const cacheKey = `${album.id}|${album.cover_url ?? ""}`;
  const hit = labelCache.get(cacheKey);
  if (hit) return hit;
  const c = document.createElement("canvas");
  c.width = c.height = 512;
  const ctx = c.getContext("2d")!;
  drawLabel(ctx, album, null);
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  labelCache.set(cacheKey, tex);

  if (album.cover_url) {
    void loadImage(album.cover_url).then((img) => {
      if (!img) return;
      try {
        drawLabel(ctx, album, img);
        tex.needsUpdate = true;
        onUpdate();
      } catch {
        /* canvas "tainted" (sem CORS) → mantém o selo procedural */
      }
    });
  }
  return tex;
}

/** Textura de madeira procedural para os plinths. */
const woodCache = new Map<string, THREE.CanvasTexture>();
export function getWoodTexture(base: string, dark: string): THREE.CanvasTexture {
  const key = base + dark;
  const hit = woodCache.get(key);
  if (hit) return hit;
  const w = 1024;
  const h = 256;
  const c = document.createElement("canvas");
  c.width = w;
  c.height = h;
  const ctx = c.getContext("2d")!;
  ctx.fillStyle = base;
  ctx.fillRect(0, 0, w, h);
  for (let i = 0; i < 140; i++) {
    const y = Math.random() * h;
    const amp = 2 + Math.random() * 6;
    const freq = 0.004 + Math.random() * 0.01;
    ctx.strokeStyle = dark;
    ctx.globalAlpha = 0.08 + Math.random() * 0.18;
    ctx.lineWidth = 0.6 + Math.random() * 2.2;
    ctx.beginPath();
    for (let x = 0; x <= w; x += 8) {
      const yy = y + Math.sin(x * freq + i) * amp;
      if (x === 0) ctx.moveTo(x, yy);
      else ctx.lineTo(x, yy);
    }
    ctx.stroke();
  }
  ctx.globalAlpha = 1;
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.wrapS = tex.wrapT = THREE.RepeatWrapping;
  tex.anisotropy = 8;
  woodCache.set(key, tex);
  return tex;
}
