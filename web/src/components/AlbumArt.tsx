import { useState } from "react";

interface AlbumArtProps {
  src: string | null;
  albumName: string;
  artistName: string;
  spineColor: string;
}

export function AlbumArt({ src, albumName, artistName, spineColor }: AlbumArtProps) {
  const [failed, setFailed] = useState(false);

  if (!src || failed) {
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
      loading="lazy"
      onError={() => setFailed(true)}
    />
  );
}
