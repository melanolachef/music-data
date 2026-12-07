import { AnimatePresence, motion } from "framer-motion";
import { Disc3, Pause, Play, Square } from "lucide-react";
import type { VinylAlbum } from "../types";
import { AlbumArt } from "./AlbumArt";

interface TurntableProps {
  album: VinylAlbum | null;
  isPlaying: boolean;
  rpm: 33 | 45;
  onTogglePlay: () => void;
  onToggleRpm: () => void;
  onEject: () => void;
}

const DISC_SPRING = {
  type: "spring" as const,
  stiffness: 320,
  damping: 30,
  mass: 0.95,
};

const TONEARM_TRANSITION = {
  type: "spring" as const,
  stiffness: 180,
  damping: 26,
  mass: 1.1,
};

export function Turntable({
  album,
  isPlaying,
  rpm,
  onTogglePlay,
  onToggleRpm,
  onEject,
}: TurntableProps) {
  const spinDuration = rpm === 33 ? "3.6s" : "2.6s";
  const armAngle = album && isPlaying ? 24 : album ? 14 : 0;

  return (
    <div className="turntable-perspective">
      <div className="turntable-plinth" role="region" aria-label="Toca-discos interativo">
        <div className="turntable-deck">
          {/* Left: Platter & Spinning Vinyl */}
          <div className="platter-well">
            <div className="platter-ring">
              <AnimatePresence mode="wait">
                {album ? (
                  <motion.div
                    key={album.id}
                    className={`vinyl-disc ${
                      isPlaying ? "vinyl-disc--spinning" : "vinyl-disc--paused"
                    }`}
                    style={{ ["--spin-duration" as string]: spinDuration }}
                    initial={{ opacity: 0, scale: 0.86, y: 26 }}
                    animate={{ opacity: 1, scale: 1, y: 0 }}
                    exit={{ opacity: 0, scale: 0.88, y: 24 }}
                    transition={DISC_SPRING}
                  >
                    <div className="vinyl-label">
                      <AlbumArt
                        src={album.cover_url}
                        albumName={album.album_name}
                        artistName={album.artist_name}
                        spineColor={album.spine_color}
                      />
                    </div>
                  </motion.div>
                ) : (
                  <motion.div
                    key="empty-platter"
                    className="platter-mat-empty"
                    initial={{ opacity: 0 }}
                    animate={{ opacity: 1 }}
                    exit={{ opacity: 0 }}
                  >
                    Escolha um vinil na estante abaixo
                  </motion.div>
                )}
              </AnimatePresence>
              <div className="vinyl-spindle" aria-hidden="true" />
            </div>
          </div>

          {/* Right: Articulated Tonearm & Tactile Controls */}
          <div className="deck-right">
            <div className="tonearm-base" aria-hidden="true">
              <motion.div
                className="tonearm-pivot"
                animate={{ rotate: armAngle }}
                transition={TONEARM_TRANSITION}
              >
                <div className="tonearm-counterweight" />
                <div className="tonearm-rod" />
                <div className="tonearm-headshell" />
              </motion.div>
            </div>

            <div className="deck-controls">
              <div className="deck-status-row">
                <span className={`strobe-led ${album && isPlaying ? "strobe-led--on" : ""}`} />
                <span className="tabular">{rpm === 33 ? "33⅓ RPM" : "45 RPM"}</span>
              </div>

              <div className="deck-buttons">
                <button
                  type="button"
                  className="deck-btn"
                  onClick={onTogglePlay}
                  disabled={!album}
                  aria-label={isPlaying ? "Pausar toca-discos" : "Tocar vinil"}
                >
                  {isPlaying ? <Pause size={13} /> : <Play size={13} />}
                  {isPlaying ? "PAUSE" : "PLAY"}
                </button>

                <button
                  type="button"
                  className="deck-btn"
                  onClick={onToggleRpm}
                  aria-label="Alternar rotação 33 ou 45 RPM"
                  title="Alternar 33⅓ / 45 RPM"
                >
                  <Disc3 size={13} />
                  {rpm}
                </button>

                {album && (
                  <button
                    type="button"
                    className="deck-btn"
                    onClick={onEject}
                    aria-label="Retirar vinil do prato"
                    title="Retirar vinil"
                  >
                    <Square size={11} />
                  </button>
                )}
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
