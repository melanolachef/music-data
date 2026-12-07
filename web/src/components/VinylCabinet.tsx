import { useCallback, useRef, useState, type CSSProperties } from "react";
import type { VinylAlbum } from "../types";
import { AlbumArt } from "./AlbumArt";

interface VinylCabinetProps {
  albums: VinylAlbum[];
  selectedAlbumId: string | null;
  onSelectAlbum: (album: VinylAlbum, fromRect: DOMRect | null) => void;
}

/**
 * Estante de vinis.
 *
 * Por que não pisca mais: as áreas clicáveis (.vinyl-slot) NUNCA se movem.
 * Só os filhos visuais (lombada, prévia) recebem transform — antes as
 * lombadas vizinhas deslizavam 44px para o lado, saíam de baixo do cursor e
 * disparavam um novo hover a cada frame.
 *
 * Existe UMA única prévia (capa saindo da estante), reposicionada no eixo X.
 * Nada é montado/desmontado durante o hover → nenhum flash de imagem.
 */
export function VinylCabinet({ albums, selectedAlbumId, onSelectAlbum }: VinylCabinetProps) {
  const recessRef = useRef<HTMLDivElement | null>(null);
  const slotRefs = useRef<(HTMLButtonElement | null)[]>([]);
  const previewCoverRef = useRef<HTMLDivElement | null>(null);
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);
  const [previewX, setPreviewX] = useState(0);
  const [visible, setVisible] = useState(false);
  const visibleRef = useRef(false);

  const maxPlays = Math.max(...albums.map((a) => a.total_scrobbles), 1);

  const showFor = useCallback((idx: number) => {
    const slot = slotRefs.current[idx];
    const recess = recessRef.current;
    if (!slot || !recess) return;
    const half = 104;
    const center = slot.offsetLeft - recess.scrollLeft + slot.offsetWidth / 2;
    const x = Math.min(Math.max(center, half), recess.clientWidth - half);
    setHoverIdx(idx);
    setPreviewX(x);
    if (!visibleRef.current) {
      // posiciona sem transição e só então revela (evita deslizar de onde estava)
      visibleRef.current = true;
      requestAnimationFrame(() => requestAnimationFrame(() => setVisible(true)));
    }
  }, []);

  const hide = useCallback(() => {
    visibleRef.current = false;
    setVisible(false);
  }, []);

  const hovered = hoverIdx !== null ? albums[hoverIdx] : null;

  return (
    <section className="cabinet-section" aria-label="Estante de vinis dos álbuns mais ouvidos">
      <div className="cabinet-caption-row">
        <span>Estante · top {albums.length} álbuns</span>
        <span className="cabinet-caption-hint">Passe o mouse para puxar o disco · clique para tocar</span>
      </div>

      <div className="cabinet-frame">
        <div className="cabinet-recess" ref={recessRef} onPointerLeave={hide}>
          <div className="cabinet-row">
            {albums.map((album, idx) => {
              const onDeck = selectedAlbumId === album.id;
              const spineWidth = Math.round(22 + (album.total_scrobbles / maxPlays) * 12);
              return (
                <button
                  key={album.id}
                  ref={(el) => {
                    slotRefs.current[idx] = el;
                  }}
                  type="button"
                  className="vinyl-slot"
                  data-hovered={visible && hoverIdx === idx ? "" : undefined}
                  data-on-deck={onDeck ? "" : undefined}
                  aria-label={`${album.album_name}, ${album.artist_name} — ${album.total_scrobbles} reproduções${
                    onDeck ? " (no toca-discos)" : ""
                  }`}
                  aria-pressed={onDeck}
                  onPointerEnter={(e) => {
                    if (e.pointerType === "mouse") showFor(idx);
                  }}
                  onFocus={(e) => {
                    if (e.currentTarget.matches(":focus-visible")) showFor(idx);
                  }}
                  onBlur={hide}
                  onClick={() => {
                    const fromRect =
                      visible && hoverIdx === idx && previewCoverRef.current
                        ? previewCoverRef.current.getBoundingClientRect()
                        : (slotRefs.current[idx]?.getBoundingClientRect() ?? null);
                    hide();
                    onSelectAlbum(album, fromRect);
                  }}
                  style={{ ["--spine-w" as string]: `${spineWidth}px` } as CSSProperties}
                >
                  <span className="vinyl-spine" style={{ backgroundColor: album.spine_color }}>
                    <span className="vinyl-spine-rank tabular">{String(album.shelf_rank).padStart(2, "0")}</span>
                    <span className="vinyl-spine-title">{album.album_name}</span>
                    <span className="vinyl-spine-rank tabular">
                      {album.release_year ? `’${String(album.release_year).slice(-2)}` : "LP"}
                    </span>
                  </span>
                </button>
              );
            })}
          </div>

          {/* Prévia única: a capa "sai" de trás da borda frontal da estante */}
          <div
            className="shelf-preview"
            data-visible={visible ? "" : undefined}
            style={{ transform: `translate3d(${previewX}px, 0, 0)` }}
            aria-hidden="true"
          >
            <div className="preview-sleeve">
              <div className="preview-disc" />
              <div className="preview-cover" ref={previewCoverRef}>
                {hovered && (
                  <AlbumArt
                    key={hovered.id}
                    src={hovered.cover_url}
                    albumName={hovered.album_name}
                    artistName={hovered.artist_name}
                    spineColor={hovered.spine_color}
                    eager
                  />
                )}
              </div>
              {hovered && (
                <div className="preview-caption">
                  <span className="preview-caption-album">{hovered.album_name}</span>
                  <span className="preview-caption-meta">
                    <span>{hovered.artist_name}</span>
                    <span className="tabular">{hovered.total_scrobbles}×</span>
                  </span>
                </div>
              )}
            </div>
          </div>

          <div className="cabinet-lip" aria-hidden="true" />
        </div>
      </div>
    </section>
  );
}
