import { useState } from "react";

interface AlbumArtProps {
  src: string | null;
  albumName: string;
  artistName: string;
  spineColor: string;
  /** imagens que aparecem por interação (prévia, encarte) não devem ser lazy */
  eager?: boolean;
}

const preloaded = new Set<string>();

/** Baixa e decodifica as capas antecipadamente — hover e troca de disco ficam instantâneos. */
export function preloadCovers(urls: (string | null)[]) {
  for (const url of urls) {
    if (!url || preloaded.has(url)) continue;
    preloaded.add(url);
    const img = new Image();
    img.decoding = "async";
    img.src = url;
    void img.decode?.().catch(() => undefined);
  }
}

export function AlbumArt({ src, albumName, artistName, spineColor, eager = false }: AlbumArtProps) {
  const [failedSrc, setFailedSrc] = useState<string | null>(null);

  if (!src || failedSrc === src) {
    return (
      <div
        className="art-fallback"
        style={{ ["--fallback-bg" as string]: spineColor }}
        aria-label={`${albumName} — ${artistName}`}
      >
        <span className="art-fallback-artist">{artistName}</span>
        <span className="art-fallback-title">{albumName}</span>
      </div>
    );
  }

  return (
    <img
      src={src}
      alt={`Capa do álbum ${albumName} de ${artistName}`}
      className="art-img"
      loading={eager ? "eager" : "lazy"}
      decoding="async"
      draggable={false}
      onError={() => setFailedSrc(src)}
    />
  );
}
