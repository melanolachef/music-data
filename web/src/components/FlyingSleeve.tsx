import { useLayoutEffect, useRef } from "react";
import type { VinylAlbum } from "../types";
import { AlbumArt } from "./AlbumArt";

interface FlyingSleeveProps {
  album: VinylAlbum;
  from: DOMRect;
  onDone: () => void;
}

/**
 * Liga espacialmente a estante ao toca-discos: a capa sai da estante e voa até
 * o prato; no meio do caminho o disco 3D assume (entrando pela frente do deck).
 * WAAPI em transform/opacity → roda no compositor, sem re-render do React.
 */
export function FlyingSleeve({ album, from, onDone }: FlyingSleeveProps) {
  const ref = useRef<HTMLDivElement | null>(null);

  useLayoutEffect(() => {
    const el = ref.current;
    const target = document.querySelector<HTMLElement>("[data-deck-target] .deck-viewport");
    if (!el || !target) {
      onDone();
      return;
    }
    const to = target.getBoundingClientRect();
    const size = Math.min(to.width, to.height) * 0.42;
    const toX = to.left + to.width * 0.43 - size / 2;
    const toY = to.top + to.height * 0.5 - size / 2;
    const s = size / from.width;

    const anim = el.animate(
      [
        { transform: `translate3d(${from.left}px, ${from.top}px, 0) scale(1) rotate(0deg)`, opacity: 1 },
        {
          transform: `translate3d(${(from.left + toX) / 2}px, ${Math.min(from.top, toY) - 40}px, 0) scale(${(1 + s) / 2}) rotate(-4deg)`,
          opacity: 1,
          offset: 0.45,
        },
        { transform: `translate3d(${toX}px, ${toY}px, 0) scale(${s}) rotate(-8deg)`, opacity: 0 },
      ],
      { duration: 560, easing: "cubic-bezier(0.32, 0.72, 0, 1)", fill: "forwards" }
    );
    anim.onfinish = onDone;
    anim.oncancel = onDone;
    return () => {
      anim.onfinish = null;
      anim.oncancel = null;
      anim.cancel();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <div
      ref={ref}
      className="flying-sleeve"
      style={{ width: from.width, height: from.width, transform: `translate3d(${from.left}px, ${from.top}px, 0)` }}
      aria-hidden="true"
    >
      <AlbumArt
        src={album.cover_url}
        albumName={album.album_name}
        artistName={album.artist_name}
        spineColor={album.spine_color}
        eager
      />
    </div>
  );
}
