import { Component, lazy, Suspense, useEffect, useState, type ReactNode } from "react";
import { useReducedMotion } from "framer-motion";
import { ArrowDownToLine, Disc3, Hand, Pause, Play } from "lucide-react";
import type { VinylAlbum } from "../types";
import { DEFAULT_MODEL, TURNTABLE_MODELS, type TurntableModelId } from "../three/models";

// O motor 3D (three.js) é carregado sob demanda: o resto da página pinta antes.
const TurntableScene = lazy(() => import("../three/TurntableScene"));

interface TurntableProps {
  album: VinylAlbum | null;
  isPlaying: boolean;
  rpm: 33 | 45;
  onSetPlaying: (playing: boolean) => void;
  onToggleRpm: () => void;
  onEject: () => void;
}

const MODEL_STORAGE_KEY = "vinyl-room:turntable-model";

function readStoredModel(): TurntableModelId {
  try {
    const v = window.localStorage.getItem(MODEL_STORAGE_KEY);
    if (v && TURNTABLE_MODELS.some((m) => m.id === v)) return v as TurntableModelId;
  } catch {
    /* storage indisponível */
  }
  return DEFAULT_MODEL;
}

function hasWebGL(): boolean {
  try {
    const c = document.createElement("canvas");
    return Boolean(c.getContext("webgl2") ?? c.getContext("webgl"));
  } catch {
    return false;
  }
}

class SceneBoundary extends Component<{ fallback: ReactNode; children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  render() {
    return this.state.failed ? this.props.fallback : this.props.children;
  }
}

export function Turntable({ album, isPlaying, rpm, onSetPlaying, onToggleRpm, onEject }: TurntableProps) {
  const [modelId, setModelId] = useState<TurntableModelId>(readStoredModel);
  const [webgl] = useState(hasWebGL);
  const reducedMotion = Boolean(useReducedMotion());

  useEffect(() => {
    try {
      window.localStorage.setItem(MODEL_STORAGE_KEY, modelId);
    } catch {
      /* ok */
    }
  }, [modelId]);

  const fallback = (
    <div className="deck-fallback">
      <Disc3 size={28} aria-hidden="true" />
      <span>Seu navegador não suporta WebGL — o toca-discos 3D não pôde ser exibido.</span>
    </div>
  );

  return (
    <div className="deck-stage" data-deck-target>
      <div className="deck-viewport" role="region" aria-label="Toca-discos 3D interativo">
        {webgl ? (
          <SceneBoundary fallback={fallback}>
            <Suspense fallback={<div className="deck-loading" aria-hidden="true" />}>
              <TurntableScene
                album={album}
                isPlaying={isPlaying}
                rpm={rpm}
                modelId={modelId}
                reducedMotion={reducedMotion}
                onPlayChange={onSetPlaying}
                onToggleRpm={onToggleRpm}
              />
            </Suspense>
          </SceneBoundary>
        ) : (
          fallback
        )}

        {!album && <p className="deck-hint deck-hint--center">Escolha um vinil na estante</p>}
        {album && !isPlaying && (
          <p className="deck-hint">
            <Hand size={12} aria-hidden="true" />
            Arraste o braço até o disco · gire o vinil com o mouse
          </p>
        )}
      </div>

      <div className="deck-toolbar">
        <div className="deck-transport" role="group" aria-label="Controles do toca-discos">
          <button
            type="button"
            className="deck-btn deck-btn--primary"
            onClick={() => onSetPlaying(!isPlaying)}
            disabled={!album}
            aria-label={isPlaying ? "Pausar" : "Tocar"}
          >
            {isPlaying ? <Pause size={14} /> : <Play size={14} />}
          </button>
          <button
            type="button"
            className="deck-btn"
            onClick={onToggleRpm}
            aria-label={`Rotação atual ${rpm === 33 ? "33⅓" : "45"} RPM. Alternar`}
          >
            <span className={`deck-led ${isPlaying && album ? "deck-led--on" : ""}`} aria-hidden="true" />
            <span className="tabular">{rpm === 33 ? "33⅓" : "45"}</span>
          </button>
          <button
            type="button"
            className="deck-btn"
            onClick={onEject}
            disabled={!album}
            aria-label="Devolver o vinil à estante"
          >
            <ArrowDownToLine size={14} />
          </button>
        </div>

        <div className="model-picker" role="radiogroup" aria-label="Modelo do toca-discos">
          {TURNTABLE_MODELS.map((m) => (
            <button
              key={m.id}
              type="button"
              role="radio"
              aria-checked={modelId === m.id}
              className={`model-chip ${modelId === m.id ? "model-chip--active" : ""}`}
              onClick={() => setModelId(m.id)}
              title={m.tagline}
            >
              <span className="model-swatch" style={{ background: m.swatch }} aria-hidden="true" />
              {m.name}
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}
