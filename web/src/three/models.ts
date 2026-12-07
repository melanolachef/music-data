/**
 * Catálogo de toca-discos. Tudo procedural — cada modelo é só um conjunto de
 * parâmetros de geometria/material consumido por TurntableScene.
 * Unidades: raio do LP = 1.
 */

export type TurntableModelId = "walnut" | "dj" | "acrylic" | "suitcase";

export interface TurntableModel {
  id: TurntableModelId;
  name: string;
  tagline: string;
  /** cor usada no seletor (DOM) */
  swatch: string;
  plinth: {
    w: number;
    d: number;
    h: number;
    radius: number;
    kind: "wood" | "metal" | "acrylic" | "suitcase";
    color: string;
    colorDark: string;
    roughness: number;
    metalness: number;
  };
  /** posição do centro do prato no topo do plinth (x, z) */
  platter: { x: number; z: number; radius: number; kind: "aluminum" | "strobe" | "acrylic" | "rubber"; color: string };
  arm: {
    pivotX: number;
    pivotZ: number;
    /** comprimento efetivo pivô → agulha */
    length: number;
    kind: "straight" | "s-shape";
    color: string;
    metalness: number;
    roughness: number;
  };
  /** posição (x, z) do botão start/stop e dos botões de rotação */
  controls: { startX: number; startZ: number; rpmX: number; rpmZ: number; style: "round" | "square" };
  led: string;
  extras: { pitchFader?: boolean; targetLight?: boolean; lid?: boolean; speaker?: boolean; feet?: boolean };
}

export const TURNTABLE_MODELS: TurntableModel[] = [
  {
    id: "walnut",
    name: "Walnut Classic",
    tagline: "Nogueira, prato de alumínio escovado",
    swatch: "#5c3f2b",
    plinth: { w: 3.3, d: 2.55, h: 0.32, radius: 0.08, kind: "wood", color: "#6a4630", colorDark: "#2a1a10", roughness: 0.55, metalness: 0 },
    platter: { x: -0.42, z: 0.02, radius: 1.06, kind: "aluminum", color: "#c9c4bb" },
    arm: { pivotX: 1.12, pivotZ: -0.78, length: 1.72, kind: "straight", color: "#d7d2c8", metalness: 1, roughness: 0.22 },
    controls: { startX: -1.38, startZ: 1.06, rpmX: 0.55, rpmZ: 1.1, style: "round" },
    led: "#ff8a4c",
    extras: { feet: true },
  },
  {
    id: "dj",
    name: "Pro DJ",
    tagline: "Direct drive, braço em S, pitch",
    swatch: "#3a3c40",
    plinth: { w: 3.45, d: 2.6, h: 0.34, radius: 0.06, kind: "metal", color: "#3b3d42", colorDark: "#1c1d20", roughness: 0.42, metalness: 0.65 },
    platter: { x: -0.45, z: 0.0, radius: 1.08, kind: "strobe", color: "#b9bbbf" },
    arm: { pivotX: 1.18, pivotZ: -0.82, length: 1.74, kind: "s-shape", color: "#e1e3e6", metalness: 1, roughness: 0.18 },
    controls: { startX: -1.42, startZ: 1.05, rpmX: -0.95, rpmZ: 1.1, style: "square" },
    led: "#ff3b2f",
    extras: { pitchFader: true, targetLight: true, feet: true },
  },
  {
    id: "acrylic",
    name: "Clear Acrylic",
    tagline: "Acrílico transparente, braço de carbono",
    swatch: "#cfe3e6",
    plinth: { w: 3.2, d: 2.45, h: 0.2, radius: 0.04, kind: "acrylic", color: "#e8f4f6", colorDark: "#9fb8bd", roughness: 0.05, metalness: 0 },
    platter: { x: -0.4, z: 0.02, radius: 1.05, kind: "acrylic", color: "#f2fbfc" },
    arm: { pivotX: 1.1, pivotZ: -0.76, length: 1.7, kind: "straight", color: "#1b1b1d", metalness: 0.3, roughness: 0.35 },
    controls: { startX: -1.36, startZ: 1.0, rpmX: 0.5, rpmZ: 1.02, style: "round" },
    led: "#8fe3ff",
    extras: { feet: true },
  },
  {
    id: "suitcase",
    name: "Retro Suitcase",
    tagline: "Maleta portátil com alto-falante",
    swatch: "#2f7f7a",
    plinth: { w: 3.5, d: 2.7, h: 0.55, radius: 0.16, kind: "suitcase", color: "#2f7f7a", colorDark: "#1b4a47", roughness: 0.8, metalness: 0 },
    platter: { x: -0.35, z: -0.05, radius: 0.9, kind: "rubber", color: "#1a1a1a" },
    arm: { pivotX: 1.2, pivotZ: -0.8, length: 1.7, kind: "straight", color: "#efe6d4", metalness: 0.2, roughness: 0.4 },
    controls: { startX: -1.42, startZ: 1.08, rpmX: -1.02, rpmZ: 1.12, style: "round" },
    led: "#ffd36b",
    extras: { lid: true, speaker: true },
  },
];

export const DEFAULT_MODEL: TurntableModelId = "walnut";

export function getModel(id: string | null | undefined): TurntableModel {
  return TURNTABLE_MODELS.find((m) => m.id === id) ?? TURNTABLE_MODELS[0];
}
