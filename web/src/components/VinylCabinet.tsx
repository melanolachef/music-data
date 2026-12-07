import { AnimatePresence, motion } from "framer-motion";
import { useState } from "react";
import type { VinylAlbum } from "../types";
import { AlbumArt } from "./AlbumArt";

interface VinylCabinetProps {
  albums: VinylAlbum[];
  selectedAlbumId: string | null;
  onSelectAlbum: (album: VinylAlbum) => void;
}

const HOVER_SPRING = {
  type: "spring" as const,
  stiffness: 380,
  damping: 30,
  mass: 0.85,
};

export function VinylCabinet({
  albums,
  selectedAlbumId,
  onSelectAlbum,
}: VinylCabinetProps) {
  const [hoveredIdx, setHoveredIdx] = useState<number | null>(null);

  const maxPlays = Math.max(...albums.map((a) => a.total_scrobbles), 1);

  return (
    <section className="cabinet-section" aria-label="Estante de vinis dos álbuns mais ouvidos">
      <div className="cabinet-caption-row">
        <span>ESTANTE DE VINIS · TOP {albums.length} ÁLBUNS</span>
        <span>HOVER PARA VER A CAPA · CLIQUE PARA TOCAR</span>
      </div>

      <div className="cabinet-frame">
        <div
          className="cabinet-recess"
          onMouseLeave={() => setHoveredIdx(null)}
        >
          {albums.map((album, idx) => {
            const isHovered = hoveredIdx === idx;
            const isSelected = selectedAlbumId === album.id;

            // Gentle parting of neighboring vinyl spines when one is pulled out (tactile 1:1 craft)
            let shiftX = 0;
            if (hoveredIdx !== null && hoveredIdx !== idx) {
              const distance = idx - hoveredIdx;
              if (Math.abs(distance) === 1) {
                shiftX = distance > 0 ? 44 : -44;
              } else if (Math.abs(distance) === 2) {
                shiftX = distance > 0 ? 18 : -18;
              }
            }

            // Subtle physical spine thickness proportional to scrobble count (22px..32px)
            const spineWidth = Math.round(22 + (album.total_scrobbles / maxPlays) * 10);

            return (
              <motion.div
                key={album.id}
                role="button"
                tabIndex={0}
                className="vinyl-slot"
                aria-label={`${album.album_name} por ${album.artist_name}, ${album.total_scrobbles} scrobbles`}
                aria-pressed={isSelected}
                animate={{ x: shiftX }}
                transition={HOVER_SPRING}
                style={{ zIndex: isHovered ? 50 : isSelected ? 10 : 1 }}
                onMouseEnter={() => setHoveredIdx(idx)}
                onFocus={() => setHoveredIdx(idx)}
                onBlur={() => setHoveredIdx(null)}
                onClick={() => onSelectAlbum(album)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    onSelectAlbum(album);
                  }
                }}
              >
                {/* Upright Spine inside Cabinet */}
                <motion.div
                  className={`vinyl-spine ${isSelected ? "vinyl-spine--active" : ""}`}
                  style={{
                    width: `${spineWidth}px`,
                    backgroundColor: album.spine_color,
                  }}
                  animate={{
                    opacity: isHovered ? 0.15 : isSelected ? 0.45 : 1,
                    y: isHovered ? -10 : 0,
                  }}
                  transition={HOVER_SPRING}
                >
                  <span className="vinyl-spine-rank">
                    {String(album.shelf_rank).padStart(2, "0")}
                  </span>
                  <span className="vinyl-spine-title">{album.album_name}</span>
                  <span className="vinyl-spine-rank">
                    {album.release_year ? String(album.release_year).slice(-2) : "LP"}
                  </span>
                </motion.div>

                {/* Pop-out Square Album Cover Reveal on Hover */}
                <AnimatePresence>
                  {isHovered && (
                    <motion.div
                      className="vinyl-hover-sleeve"
                      initial={{ opacity: 0, y: 18, scale: 0.78, rotateY: -42 }}
                      animate={{ opacity: 1, y: -42, scale: 1, rotateY: 0 }}
                      exit={{ opacity: 0, y: 12, scale: 0.82, rotateY: -32 }}
                      transition={HOVER_SPRING}
                    >
                      <motion.div
                        className="sleeve-peeking-vinyl"
                        initial={{ x: -24 }}
                        animate={{ x: 0 }}
                        transition={{ ...HOVER_SPRING, delay: 0.03 }}
                      />
                      <div className="sleeve-cover-card">
                        <AlbumArt
                          src={album.cover_url}
                          albumName={album.album_name}
                          artistName={album.artist_name}
                          spineColor={album.spine_color}
                        />
                        <div className="sleeve-caption-pill">
                          <div className="sleeve-caption-album">{album.album_name}</div>
                          <div className="sleeve-caption-meta">
                            <span>{album.artist_name}</span>
                            <span>{album.total_scrobbles}×</span>
                          </div>
                        </div>
                      </div>
                    </motion.div>
                  )}
                </AnimatePresence>
              </motion.div>
            );
          })}
        </div>
      </div>
    </section>
  );
}
