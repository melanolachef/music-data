import { AnimatePresence, motion } from "framer-motion";
import type { VinylAlbum } from "../types";
import { AlbumArt } from "./AlbumArt";

interface LinerNotesProps {
  album: VinylAlbum | null;
  mode: "warehouse" | "live" | "demo";
}

function formatDuration(ms: number | null): string {
  if (!ms) return "—";
  const totalSec = Math.round(ms / 1000);
  const min = Math.floor(totalSec / 60);
  const sec = totalSec % 60;
  return `${min}:${sec.toString().padStart(2, "0")}`;
}

function formatListeningTime(minutes: number): string {
  if (minutes >= 60) {
    return `${(minutes / 60).toFixed(1)}h`;
  }
  return `${Math.round(minutes)} min`;
}

export function LinerNotes({ album, mode }: LinerNotesProps) {
  return (
    <AnimatePresence mode="wait">
      {album ? (
        <motion.aside
          key={album.id}
          className="liner-card"
          initial={{ opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: -10 }}
          transition={{ duration: 0.28, ease: [0.22, 1, 0.36, 1] }}
          aria-live="polite"
        >
          <div className="liner-header">
            <div className="liner-cover-wrap">
              <AlbumArt
                src={album.cover_url}
                albumName={album.album_name}
                artistName={album.artist_name}
                spineColor={album.spine_color}
              />
            </div>
            <div>
              <div className="liner-eyebrow">
                #{album.shelf_rank} na estante · {album.primary_genre}
                {album.release_year ? ` · ${album.release_year}` : ""}
              </div>
              <h2 className="liner-album-title">{album.album_name}</h2>
              <p className="liner-artist">{album.artist_name}</p>
            </div>
          </div>

          <div className="liner-metrics-grid">
            <div className="liner-metric">
              <span className="liner-metric-label">Scrobbles</span>
              <span className="liner-metric-value tabular">
                {album.total_scrobbles.toLocaleString("pt-BR")}
              </span>
            </div>
            <div className="liner-metric">
              <span className="liner-metric-label">Tempo Ouvido</span>
              <span className="liner-metric-value tabular">
                {formatListeningTime(album.total_minutes)}
              </span>
            </div>
            <div className="liner-metric">
              <span className="liner-metric-label">
                {album.avg_popularity !== null ? "Popularidade" : "Faixas"}
              </span>
              <span className="liner-metric-value tabular">
                {album.avg_popularity !== null
                  ? `${album.avg_popularity}/100`
                  : album.unique_tracks_played}
              </span>
            </div>
          </div>

          <div className="liner-tracks">
            <div className="liner-tracks-title">
              {mode === "live"
                ? "Faixas recentes deste álbum (@Last.fm)"
                : "Lado A · Faixas mais tocadas (Gold Star Schema)"}
            </div>
            {album.tracks.length > 0 ? (
              album.tracks.slice(0, 5).map((track) => {
                const maxPlays = Math.max(...album.tracks.map((t) => t.scrobbles), 1);
                const pct = Math.max(8, Math.round((track.scrobbles / maxPlays) * 100));
                return (
                  <div key={track.track_name} className="track-row">
                    <span className="track-row-name">{track.track_name}</span>
                    <span className="tabular" style={{ fontSize: "0.75rem", color: "var(--ink-secondary)" }}>
                      {track.scrobbles}×{track.duration_ms ? ` · ${formatDuration(track.duration_ms)}` : ""}
                    </span>
                    <div className="track-bar-wrap">
                      <motion.div
                        className="track-bar-fill"
                        initial={{ scaleX: 0 }}
                        animate={{ scaleX: pct / 100 }}
                        style={{ transformOrigin: "left center" }}
                        transition={{ duration: 0.45, ease: [0.22, 1, 0.36, 1] }}
                      />
                    </div>
                  </div>
                );
              })
            ) : (
              <p style={{ margin: 0, fontSize: "0.8rem", color: "var(--ink-muted)" }}>
                Álbum tocado no período selecionado ({album.total_scrobbles} scrobbles registrados).
              </p>
            )}
          </div>
        </motion.aside>
      ) : (
        <motion.aside
          key="empty-liner"
          className="liner-card liner-empty"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
        >
          <h3>Encarte Analítico</h3>
          <p style={{ margin: 0, fontSize: "0.88rem", lineHeight: 1.55 }}>
            Passe o mouse sobre as lombadas na estante abaixo para revelar a capa de cada álbum.
            Clique em um vinil para colocá-lo no toca-discos e inspecionar os dados do Data Warehouse.
          </p>
        </motion.aside>
      )}
    </AnimatePresence>
  );
}
