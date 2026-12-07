import { ChangeEvent, FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { MotionConfig } from "framer-motion";
import { Database, Loader2, Search, Upload } from "lucide-react";
import { fetchListenBrainzShelf, fetchWarehouseShelf, resolveAlbumCovers } from "./api";
import { preloadCovers } from "./components/AlbumArt";
import { FlyingSleeve } from "./components/FlyingSleeve";
import { LinerNotes } from "./components/LinerNotes";
import { Turntable } from "./components/Turntable";
import { VinylCabinet } from "./components/VinylCabinet";
import type { ShelfPayload, VinylAlbum } from "./types";
import { parseSpotifyHistoryJson } from "./utils/spotifyHistoryParser";

const PERIOD_OPTIONS = [
  { id: "30d", label: "30D" },
  { id: "90d", label: "90D" },
  { id: "365d", label: "1A" },
  { id: "all", label: "TUDO" },
];

export function App() {
  const [sourceMode, setSourceMode] = useState<"warehouse" | "listenbrainz" | "local_json">(
    "warehouse"
  );
  const [period, setPeriod] = useState<string>("all");
  const [lbInput, setLbInput] = useState<string>("");
  const [activeLbUser, setActiveLbUser] = useState<string>("");
  const [loading, setLoading] = useState<boolean>(false);

  const [payload, setPayload] = useState<ShelfPayload | null>(null);
  const [selectedAlbum, setSelectedAlbum] = useState<VinylAlbum | null>(null);
  const [isPlaying, setIsPlaying] = useState<boolean>(false);
  const [rpm, setRpm] = useState<33 | 45>(33);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [flying, setFlying] = useState<{ key: number; album: VinylAlbum; from: DOMRect } | null>(
    null
  );
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  // Pré-carrega todas as capas assim que a estante chega
  useEffect(() => {
    if (payload) preloadCovers(payload.albums.map((a) => a.cover_url));
  }, [payload]);

  const loadWarehouse = useCallback(async (targetPeriod: string) => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const data = await fetchWarehouseShelf(targetPeriod, 16);
      setSourceMode("warehouse");
      setPayload(data);
      setSelectedAlbum(data.albums[0] ?? null);
      setIsPlaying(Boolean(data.albums[0]));
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Erro ao carregar Data Warehouse.");
    } finally {
      setLoading(false);
    }
  }, []);

  const loadListenBrainz = useCallback(async (username: string, targetPeriod: string) => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const data = await fetchListenBrainzShelf(username, targetPeriod, 16);
      setSourceMode("listenbrainz");
      setActiveLbUser(username);
      setPayload(data);
      setSelectedAlbum(data.albums[0] ?? null);
      setIsPlaying(Boolean(data.albums[0]));
    } catch (err) {
      setErrorMsg(
        err instanceof Error ? err.message : "Não foi possível consultar o ListenBrainz."
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadWarehouse("all");
  }, [loadWarehouse]);

  // Spacebar toggles play/pause
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (
        e.code === "Space" &&
        selectedAlbum &&
        !(e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement)
      ) {
        e.preventDefault();
        setIsPlaying((prev) => !prev);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [selectedAlbum]);

  const handleListenBrainzSubmit = (e: FormEvent) => {
    e.preventDefault();
    const cleaned = lbInput.trim().replace(/^@/, "");
    if (!cleaned) return;
    void loadListenBrainz(cleaned, period);
  };

  const handleJsonUpload = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setErrorMsg(null);
    try {
      const text = await file.text();
      const localShelf = parseSpotifyHistoryJson(text, file.name);
      setSourceMode("local_json");
      setPayload(localShelf);
      setSelectedAlbum(localShelf.albums[0] ?? null);
      setIsPlaying(Boolean(localShelf.albums[0]));

      // Enriquecimento assíncrono das capas 600x600 + ano + gênero via API pública do iTunes
      const resolved = await resolveAlbumCovers(
        localShelf.albums.map((a) => ({ artist_name: a.artist_name, album_name: a.album_name }))
      );
      if (resolved.length > 0) {
        const lookup = new Map(
          resolved.map((r) => [`${r.artist_name.toLowerCase()}|${r.album_name.toLowerCase()}`, r])
        );
        const hydratedAlbums = localShelf.albums.map((alb) => {
          const hit = lookup.get(`${alb.artist_name.toLowerCase()}|${alb.album_name.toLowerCase()}`);
          if (!hit) return alb;
          const year = hit.release_year ?? alb.release_year;
          return {
            ...alb,
            cover_url: hit.cover_url ?? alb.cover_url,
            release_year: year,
            release_decade: year ? `${Math.floor(year / 10) * 10}s` : alb.release_decade,
            primary_genre: hit.primary_genre ?? alb.primary_genre,
          };
        });
        const hydratedPayload: ShelfPayload = { ...localShelf, albums: hydratedAlbums };
        setPayload((cur) => (cur?.mode === "local_json" ? hydratedPayload : cur));
        setSelectedAlbum((cur) => {
          if (!cur) return hydratedAlbums[0] ?? null;
          return hydratedAlbums.find((a) => a.id === cur.id) ?? cur;
        });
      }
    } catch (err) {
      setErrorMsg(
        err instanceof Error ? err.message : "Não foi possível ler o arquivo JSON do Spotify."
      );
    } finally {
      e.target.value = "";
    }
  };

  const handlePeriodChange = (nextPeriod: string) => {
    setPeriod(nextPeriod);
    if (sourceMode === "listenbrainz" && activeLbUser) {
      void loadListenBrainz(activeLbUser, nextPeriod);
    } else {
      void loadWarehouse(nextPeriod);
    }
  };

  const handleSelectAlbum = (album: VinylAlbum, fromRect: DOMRect | null) => {
    if (album.id === selectedAlbum?.id) {
      setIsPlaying((prev) => !prev);
      return;
    }
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (fromRect && !reduce) {
      // De uma lombada (retângulo estreito) → usa um quadrado centrado nela
      const from =
        fromRect.width < 80
          ? new DOMRect(fromRect.left + fromRect.width / 2 - 60, fromRect.top - 20, 120, 120)
          : fromRect;
      setFlying({ key: Date.now(), album, from });
    }
    setSelectedAlbum(album);
    setIsPlaying(true);
  };

  return (
    <MotionConfig reducedMotion="user">
      <div className="room-shell">
        {/* Top Bar */}
        <header className="topbar">
          <div className="brand-block">
            <h1 className="brand-title">Vinyl Room</h1>
            {payload && (
              <span
                className={`brand-badge ${
                  payload.mode === "warehouse"
                    ? "brand-badge--warehouse"
                    : payload.mode === "listenbrainz" || payload.mode === "local_json"
                      ? "brand-badge--live"
                      : ""
                }`}
              >
                {payload.mode === "warehouse"
                  ? "Gold DW · Spotify"
                  : payload.mode === "listenbrainz"
                    ? `ListenBrainz · @${payload.username}`
                    : payload.mode === "local_json"
                      ? `JSON Local · ${payload.username}`
                      : "Demo Showcase"}
              </span>
            )}
          </div>

          <div className="controls-cluster">
            {payload?.mode !== "local_json" && (
              <div className="period-pills" role="group" aria-label="Período de análise">
                {PERIOD_OPTIONS.map((opt) => (
                  <button
                    key={opt.id}
                    type="button"
                    className={`period-pill ${period === opt.id ? "period-pill--active" : ""}`}
                    onClick={() => handlePeriodChange(opt.id)}
                  >
                    {opt.label}
                  </button>
                ))}
              </div>
            )}

            <form
              className="live-form"
              onSubmit={handleListenBrainzSubmit}
              title="Digite qualquer usuário público do ListenBrainz (conecte seu Spotify em listenbrainz.org)"
            >
              <span className="live-at">@</span>
              <input
                type="text"
                className="live-input"
                placeholder="ListenBrainz"
                value={lbInput}
                onChange={(e) => setLbInput(e.target.value)}
                aria-label="Digite um usuário público do ListenBrainz"
              />
              <button type="submit" className="btn btn-primary" disabled={loading}>
                {loading ? <Loader2 size={13} className="icon-spin" /> : <Search size={13} />}
                Ver
              </button>
            </form>

            <input
              ref={fileInputRef}
              type="file"
              accept=".json,application/json"
              style={{ display: "none" }}
              onChange={(e) => void handleJsonUpload(e)}
            />

            <button
              type="button"
              className="btn btn-ghost"
              onClick={() => fileInputRef.current?.click()}
              title="Importe Streaming_History_Audio_*.json do Spotify (com capas automáticas)"
            >
              <Upload size={13} />
              JSON Spotify
            </button>

            {(payload?.mode === "local_json" || payload?.mode === "listenbrainz") && (
              <button
                type="button"
                className="btn btn-ghost"
                onClick={() => void loadWarehouse(period)}
              >
                <Database size={13} />
                Meu DW
              </button>
            )}
          </div>
        </header>

        {/* Optional Demo / Live / Error Notice */}
        {errorMsg && <div className="notice-banner notice-banner--error">{errorMsg}</div>}
        {!errorMsg && payload?.notice && <div className="notice-banner">{payload.notice}</div>}

        {/* Compact Data Warehouse Telemetry Strip */}
        {payload && (
          <section className="telemetry-strip" aria-label="Métricas gerais do Data Warehouse">
            <div className="telemetry-cell">
              <span className="telemetry-label">Reproduções</span>
              <span className="telemetry-value tabular">
                {payload.stats.total_scrobbles.toLocaleString("pt-BR")}
              </span>
            </div>
            <div className="telemetry-cell">
              <span className="telemetry-label">Horas Ouvidas</span>
              <span className="telemetry-value tabular">{payload.stats.total_hours}h</span>
            </div>
            <div className="telemetry-cell">
              <span className="telemetry-label">Taxa Descoberta</span>
              <span className="telemetry-value tabular">{payload.stats.discovery_rate_pct}%</span>
            </div>
            <div className="telemetry-cell">
              <span className="telemetry-label">
                {payload.stats.longest_streak_days ? "Maior Streak" : "Gênero Topo"}
              </span>
              <span className="telemetry-value tabular">
                {payload.stats.longest_streak_days
                  ? `${payload.stats.longest_streak_days} dias`
                  : payload.stats.top_genre}
              </span>
            </div>
            <div className="telemetry-cell">
              <span className="telemetry-label">Perfil de Escuta</span>
              <span className="telemetry-value" style={{ fontSize: "0.92rem" }}>
                {payload.stats.listener_archetype}
              </span>
            </div>
          </section>
        )}

        {/* Center Stage: 3D Turntable + Editorial Liner Notes */}
        <main className="center-stage">
          <Turntable
            album={selectedAlbum}
            isPlaying={isPlaying}
            rpm={rpm}
            onSetPlaying={setIsPlaying}
            onToggleRpm={() => setRpm((prev) => (prev === 33 ? 45 : 33))}
            onEject={() => {
              setIsPlaying(false);
              setSelectedAlbum(null);
            }}
          />
          <LinerNotes album={selectedAlbum} mode={payload?.mode ?? "demo"} />
        </main>

        {/* Bottom Stage: Recessed Wooden Vinyl Cabinet */}
        {payload && payload.albums.length > 0 && (
          <VinylCabinet
            albums={payload.albums}
            selectedAlbumId={selectedAlbum?.id ?? null}
            onSelectAlbum={handleSelectAlbum}
          />
        )}
      </div>

      {flying && (
        <FlyingSleeve
          key={flying.key}
          album={flying.album}
          from={flying.from}
          onDone={() => setFlying((cur) => (cur?.key === flying.key ? null : cur))}
        />
      )}
    </MotionConfig>
  );
}
