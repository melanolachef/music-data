import { FormEvent, useCallback, useEffect, useState } from "react";
import { MotionConfig } from "framer-motion";
import { Database, Loader2, Search } from "lucide-react";
import { fetchLiveShelf, fetchWarehouseShelf } from "./api";
import { LinerNotes } from "./components/LinerNotes";
import { Turntable } from "./components/Turntable";
import { VinylCabinet } from "./components/VinylCabinet";
import type { ShelfPayload, VinylAlbum } from "./types";

const WAREHOUSE_PERIODS = [
  { id: "30d", label: "30D" },
  { id: "90d", label: "90D" },
  { id: "365d", label: "1A" },
  { id: "all", label: "TUDO" },
];

const LIVE_PERIODS = [
  { id: "7day", label: "7D" },
  { id: "1month", label: "30D" },
  { id: "3month", label: "90D" },
  { id: "12month", label: "1A" },
  { id: "overall", label: "TUDO" },
];

export function App() {
  const [sourceMode, setSourceMode] = useState<"warehouse" | "live">("warehouse");
  const [period, setPeriod] = useState<string>("all");
  const [usernameInput, setUsernameInput] = useState<string>("");
  const [activeLiveUser, setActiveLiveUser] = useState<string>("");

  const [payload, setPayload] = useState<ShelfPayload | null>(null);
  const [selectedAlbum, setSelectedAlbum] = useState<VinylAlbum | null>(null);
  const [isPlaying, setIsPlaying] = useState<boolean>(false);
  const [rpm, setRpm] = useState<33 | 45>(33);
  const [loading, setLoading] = useState<boolean>(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadWarehouse = useCallback(async (targetPeriod: string) => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const data = await fetchWarehouseShelf(targetPeriod, 16);
      setPayload(data);
      setSelectedAlbum(data.albums[0] ?? null);
      setIsPlaying(Boolean(data.albums[0]));
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Erro ao carregar Data Warehouse.");
    } finally {
      setLoading(false);
    }
  }, []);

  const loadLiveUser = useCallback(async (user: string, targetPeriod: string) => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const data = await fetchLiveShelf(user, targetPeriod, 14);
      setPayload(data);
      setSelectedAlbum(data.albums[0] ?? null);
      setIsPlaying(Boolean(data.albums[0]));
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Erro ao consultar usuário no Last.fm.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadWarehouse("all");
  }, [loadWarehouse]);

  // Spacebar toggles play/pause when not typing inside the @last.fm input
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

  const handleLiveSubmit = (e: FormEvent) => {
    e.preventDefault();
    const cleaned = usernameInput.trim().replace(/^@/, "");
    if (!cleaned) return;
    setSourceMode("live");
    setActiveLiveUser(cleaned);
    setPeriod("3month");
    void loadLiveUser(cleaned, "3month");
  };

  const handleBackToWarehouse = () => {
    setSourceMode("warehouse");
    setPeriod("all");
    void loadWarehouse("all");
  };

  const handlePeriodChange = (nextPeriod: string) => {
    setPeriod(nextPeriod);
    if (sourceMode === "live" && activeLiveUser) {
      void loadLiveUser(activeLiveUser, nextPeriod);
    } else {
      void loadWarehouse(nextPeriod);
    }
  };

  const handleSelectAlbum = (album: VinylAlbum) => {
    setSelectedAlbum(album);
    setIsPlaying(true);
  };

  const periodOptions = sourceMode === "live" ? LIVE_PERIODS : WAREHOUSE_PERIODS;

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
                    : payload.mode === "live"
                      ? "brand-badge--live"
                      : ""
                }`}
              >
                {payload.mode === "warehouse"
                  ? `Gold DW · @${payload.username}`
                  : payload.mode === "live"
                    ? `Last.fm Live · @${payload.username}`
                    : "Demo Showcase"}
              </span>
            )}
          </div>

          <div className="controls-cluster">
            <div className="period-pills" role="group" aria-label="Período de análise">
              {periodOptions.map((opt) => (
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

            <form className="live-form" onSubmit={handleLiveSubmit}>
              <span className="live-at">@</span>
              <input
                type="text"
                className="live-input"
                placeholder="seu usuário Last.fm"
                value={usernameInput}
                onChange={(e) => setUsernameInput(e.target.value)}
                aria-label="Digite um usuário público do Last.fm"
              />
              <button type="submit" className="btn btn-primary" disabled={loading}>
                {loading ? <Loader2 size={13} className="spin" /> : <Search size={13} />}
                Explorar
              </button>
            </form>

            {sourceMode === "live" && (
              <button type="button" className="btn btn-ghost" onClick={handleBackToWarehouse}>
                <Database size={13} />
                Meu DW
              </button>
            )}
          </div>
        </header>

        {/* Optional Demo / Error Notice */}
        {errorMsg && <div className="notice-banner notice-banner--error">{errorMsg}</div>}
        {!errorMsg && payload?.notice && <div className="notice-banner">{payload.notice}</div>}

        {/* Compact Data Warehouse Telemetry Strip */}
        {payload && (
          <section className="telemetry-strip" aria-label="Métricas gerais do Data Warehouse">
            <div className="telemetry-cell">
              <span className="telemetry-label">Scrobbles</span>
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
            onTogglePlay={() => setIsPlaying((prev) => !prev)}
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
    </MotionConfig>
  );
}
