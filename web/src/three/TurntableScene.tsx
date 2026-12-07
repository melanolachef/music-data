import { useEffect, useMemo, useRef, useState, type ReactElement } from "react";
import * as THREE from "three";
import { Canvas, useFrame, useThree, type ThreeEvent } from "@react-three/fiber";
import { ContactShadows, Environment, Lightformer, OrbitControls, RoundedBox } from "@react-three/drei";
import type { VinylAlbum } from "../types";
import { getModel, type TurntableModel, type TurntableModelId } from "./models";
import { getGrooveTextures, getLabelTexture, getWoodTexture } from "./textures";

/* ============================================================================
   Toca-discos 3D (react-three-fiber)
   - frameloop "demand": só renderiza quando algo se move (disco girando,
     braço em transição, câmera). Parado = 0% de GPU.
   - estado de animação vive em refs (sem re-render do React por frame).
   ============================================================================ */

export interface TurntableSceneProps {
  album: VinylAlbum | null;
  isPlaying: boolean;
  rpm: 33 | 45;
  modelId: TurntableModelId;
  reducedMotion: boolean;
  onPlayChange: (playing: boolean) => void;
  onToggleRpm: () => void;
  onSwapStart?: () => void;
}

const PLATTER_TOP = 0.13;
const RECORD_THICK = 0.012;
const RECORD_TOP = PLATTER_TOP + RECORD_THICK;
const ARM_Y = 0.25;
const OUTER_GROOVE = 0.965;
const INNER_GROOVE = 0.42;
const SIDE_SECONDS = 20 * 60;
const LIFT_TILT = 0.045;

const TAU = Math.PI * 2;
const wrap = (a: number) => {
  let x = a;
  while (x > Math.PI) x -= TAU;
  while (x < -Math.PI) x += TAU;
  return x;
};
const damp = (cur: number, target: number, k: number, dt: number) =>
  cur + (target - cur) * (1 - Math.exp(-k * dt));
const easeOutCubic = (t: number) => 1 - Math.pow(1 - t, 3);
const easeInOutCubic = (t: number) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
const clamp01 = (t: number) => Math.min(1, Math.max(0, t));

/** Geometria do braço: raio da agulha em função do ângulo e o inverso. */
function useArmGeometry(model: TurntableModel) {
  return useMemo(() => {
    const { pivotX, pivotZ, length } = model.arm;
    const cx = model.platter.x;
    const cz = model.platter.z;
    const radiusAt = (theta: number) => {
      const sx = pivotX + length * Math.sin(theta);
      const sz = pivotZ + length * Math.cos(theta);
      return Math.hypot(sx - cx, sz - cz);
    };
    // ângulo de raio mínimo (agulha mais próxima do spindle)
    let thetaMin = 0;
    let rMin = Infinity;
    for (let t = 0; t > -1.6; t -= 0.002) {
      const r = radiusAt(t);
      if (r < rMin) {
        rMin = r;
        thetaMin = t;
      }
    }
    const angleForRadius = (r: number) => {
      let lo = thetaMin;
      let hi = 0;
      for (let i = 0; i < 40; i++) {
        const mid = (lo + hi) / 2;
        if (radiusAt(mid) > r) hi = mid;
        else lo = mid;
      }
      return (lo + hi) / 2;
    };
    const rest = 0;
    const thetaInner = angleForRadius(INNER_GROOVE);
    const thetaOuter = angleForRadius(OUTER_GROOVE);
    return { radiusAt, angleForRadius, rest, thetaInner, thetaOuter };
  }, [model]);
}

type Phase = "idle" | "returning" | "lifting" | "dropping";

interface Sim {
  phase: Phase;
  t: number;
  armAngle: number;
  lift: number;
  progress: number;
  parked: boolean;
  rot: number;
  omega: number;
  dragArm: boolean;
  dragArmTarget: number;
  scratching: boolean;
  lastPointerAngle: number;
  lastPointerTime: number;
  scratchOmega: number;
  recX: number;
  recY: number;
  recZ: number;
  btnPress: number;
  rpmPress: number;
  modelT: number;
  pendingId: string | null;
}

function Deck(props: TurntableSceneProps) {
  const { album, isPlaying, rpm, modelId, reducedMotion, onPlayChange, onToggleRpm } = props;
  const model = getModel(modelId);
  const geo = useArmGeometry(model);
  const invalidate = useThree((s) => s.invalidate);
  const controls = useThree((s) => s.controls) as unknown as { enabled: boolean } | null;
  // r3f registra seus listeners antes do OrbitControls no mesmo elemento,
  // então desligar aqui no pointerdown impede a câmera de girar durante o gesto.
  const lockCamera = (locked: boolean) => {
    if (controls) controls.enabled = !locked;
  };

  const [shown, setShown] = useState<VinylAlbum | null>(album);
  const latest = useRef({ album, isPlaying, rpm, shown, geo, model, reducedMotion });
  latest.current = { album, isPlaying, rpm, shown, geo, model, reducedMotion };

  const sim = useRef<Sim>({
    phase: "idle",
    t: 0,
    armAngle: 0,
    lift: 1,
    progress: 0,
    parked: true,
    rot: 0,
    omega: 0,
    dragArm: false,
    dragArmTarget: 0,
    scratching: false,
    lastPointerAngle: 0,
    lastPointerTime: 0,
    scratchOmega: 0,
    recX: 0,
    recY: 0,
    recZ: 0,
    btnPress: 0,
    rpmPress: 0,
    modelT: 1,
    pendingId: album?.id ?? null,
  });

  const deckRef = useRef<THREE.Group>(null);
  const recordRef = useRef<THREE.Group>(null);
  const discRef = useRef<THREE.Group>(null);
  const armYawRef = useRef<THREE.Group>(null);
  const armLiftRef = useRef<THREE.Group>(null);
  const ledRef = useRef<THREE.MeshStandardMaterial>(null);
  const startBtnRef = useRef<THREE.Group>(null);
  const rpmBtnRef = useRef<THREE.Group>(null);
  const rpmLed33 = useRef<THREE.MeshStandardMaterial>(null);
  const rpmLed45 = useRef<THREE.MeshStandardMaterial>(null);

  // Troca de modelo → pequena animação de "assentar" o aparelho
  const firstModel = useRef(true);
  useEffect(() => {
    if (firstModel.current) {
      firstModel.current = false;
      return;
    }
    if (!latest.current.reducedMotion) sim.current.modelT = 0;
    invalidate();
  }, [modelId, invalidate]);

  // Qualquer mudança de prop acorda o loop "demand"
  useEffect(() => {
    invalidate();
  }, [album, isPlaying, rpm, invalidate]);

  // Quando o usuário dá play estando com o braço estacionado
  useEffect(() => {
    if (isPlaying) sim.current.parked = false;
  }, [isPlaying]);

  const groove = useMemo(() => getGrooveTextures(), []);
  const labelTex = useMemo(() => (shown ? getLabelTexture(shown, invalidate) : null), [shown, invalidate]);

  const plane = useMemo(() => new THREE.Plane(), []);
  const hit = useMemo(() => new THREE.Vector3(), []);

  const pointerOnPlane = (e: ThreeEvent<PointerEvent>, y: number) => {
    plane.set(new THREE.Vector3(0, 1, 0), -y);
    return e.ray.intersectPlane(plane, hit);
  };

  /* --------------------------- Loop de animação --------------------------- */
  useFrame((_, delta) => {
    const s = sim.current;
    const L = latest.current;
    const g = L.geo;
    const m = L.model;
    const dt = Math.min(delta, 1 / 20);
    const desiredId = L.album?.id ?? null;
    const shownId = L.shown?.id ?? null;

    if (desiredId !== shownId && s.phase === "idle") {
      s.phase = "returning";
      s.t = 0;
    }

    let armTarget = g.rest;
    let liftTarget = 1;
    let motorOn = false;

    switch (s.phase) {
      case "returning": {
        armTarget = g.rest;
        liftTarget = 1;
        const atRest = Math.abs(s.armAngle - g.rest) < 0.06 || !L.shown;
        if (atRest || L.reducedMotion) {
          s.t = 0;
          s.phase = L.shown ? "lifting" : "dropping";
          if (!L.shown) {
            setShown(L.album);
            s.pendingId = desiredId;
            s.progress = 0;
          }
        }
        break;
      }
      case "lifting": {
        // Disco sai pela frente (em direção à estante) — saída mais rápida que a entrada
        s.t += dt / (L.reducedMotion ? 0.01 : 0.34);
        const k = easeInOutCubic(clamp01(s.t));
        s.recY = Math.sin(k * Math.PI * 0.5) * 0.45;
        s.recZ = k * 4.2;
        if (s.t >= 1) {
          setShown(L.album);
          s.pendingId = desiredId;
          s.progress = 0;
          s.parked = true;
          s.t = 0;
          s.phase = L.album ? "dropping" : "idle";
          if (!L.album) {
            s.recY = 0;
            s.recZ = 0;
          }
        }
        break;
      }
      case "dropping": {
        if ((L.shown?.id ?? null) !== s.pendingId) break; // aguarda o React aplicar o novo selo
        s.t += dt / (L.reducedMotion ? 0.01 : 0.62);
        const t = clamp01(s.t);
        if (t < 0.68) {
          const k = easeOutCubic(t / 0.68);
          s.recZ = (1 - k) * 4.2;
          s.recY = 0.32 + (1 - k) * 0.35;
        } else {
          const k = (t - 0.68) / 0.32;
          s.recZ = 0;
          s.recY = 0.32 * (1 - k * k);
        }
        if (s.t >= 1) {
          s.recY = 0;
          s.recZ = 0;
          s.phase = "idle";
        }
        break;
      }
      case "idle": {
        if (L.shown && L.isPlaying) {
          s.parked = false;
          const r = OUTER_GROOVE - s.progress * (OUTER_GROOVE - INNER_GROOVE);
          armTarget = g.angleForRadius(r);
          const aligned = Math.abs(s.armAngle - armTarget) < 0.012;
          liftTarget = aligned ? 0 : 1;
          motorOn = true;
          if (s.lift < 0.15 && !s.scratching) {
            s.progress += (dt / SIDE_SECONDS) * (L.rpm / 33.33);
            if (s.progress >= 1) {
              s.progress = 0;
              s.parked = true;
              onPlayChange(false);
            }
          }
        } else if (L.shown && !s.parked) {
          // Pausa = cue lift: o braço sobe e fica sobre o sulco
          armTarget = s.armAngle;
          liftTarget = 1;
        } else {
          armTarget = g.rest;
          liftTarget = 1;
        }
        break;
      }
    }

    // Arrastar o braço sobrescreve o alvo
    if (s.dragArm) {
      armTarget = s.dragArmTarget;
      liftTarget = 1;
    }

    s.armAngle = damp(s.armAngle, armTarget, s.dragArm ? 18 : 5.5, dt);
    s.lift = damp(s.lift, liftTarget, liftTarget > s.lift ? 14 : 6, dt);

    // Motor: sobe rápido, desce com inércia
    const targetOmega = motorOn ? (L.rpm / 60) * TAU : 0;
    if (s.scratching) {
      s.omega = s.scratchOmega;
    } else {
      s.omega = damp(s.omega, targetOmega, targetOmega > s.omega ? 3.2 : 1.6, dt);
      if (Math.abs(s.omega) < 0.002 && targetOmega === 0) s.omega = 0;
      s.rot -= s.omega * dt;
    }

    s.btnPress = Math.max(0, s.btnPress - dt * 6);
    s.rpmPress = Math.max(0, s.rpmPress - dt * 6);
    if (s.modelT < 1) s.modelT = Math.min(1, s.modelT + dt / 0.45);

    // ---- aplica nos objetos
    if (deckRef.current) {
      const k = easeOutCubic(s.modelT);
      deckRef.current.position.y = (1 - k) * 0.35;
      deckRef.current.scale.setScalar(0.96 + 0.04 * k);
    }
    if (recordRef.current) {
      recordRef.current.position.set(m.platter.x + s.recX, s.recY, m.platter.z + s.recZ);
      recordRef.current.rotation.x = s.recY > 0.01 && s.recZ > 0.05 ? -0.12 * Math.min(1, s.recZ) : 0;
    }
    if (discRef.current) discRef.current.rotation.y = s.rot;
    if (armYawRef.current) armYawRef.current.rotation.y = s.armAngle;
    if (armLiftRef.current) armLiftRef.current.rotation.x = -s.lift * LIFT_TILT;
    if (ledRef.current) ledRef.current.emissiveIntensity = 0.2 + Math.min(1, s.omega / 3) * 3.2;
    if (startBtnRef.current) startBtnRef.current.position.y = -s.btnPress * 0.018;
    if (rpmBtnRef.current) rpmBtnRef.current.position.y = -s.rpmPress * 0.018;
    if (rpmLed33.current) rpmLed33.current.emissiveIntensity = L.rpm === 33 ? 2.6 : 0.05;
    if (rpmLed45.current) rpmLed45.current.emissiveIntensity = L.rpm === 45 ? 2.6 : 0.05;

    const moving =
      s.phase !== "idle" ||
      Math.abs(s.armAngle - armTarget) > 1e-4 ||
      Math.abs(s.lift - liftTarget) > 1e-3 ||
      Math.abs(s.omega) > 1e-3 ||
      s.dragArm ||
      s.scratching ||
      s.btnPress > 0 ||
      s.rpmPress > 0 ||
      s.modelT < 1;
    if (moving) invalidate();
  });

  /* ------------------------------ Interações ------------------------------ */
  const setCursor = (c: string) => {
    document.body.style.cursor = c;
  };

  const hoverHandlers = (cursor: string) => ({
    onPointerOver: (e: ThreeEvent<PointerEvent>) => {
      e.stopPropagation();
      const s = sim.current;
      if (!s.dragArm && !s.scratching) setCursor(cursor);
    },
    onPointerOut: () => {
      const s = sim.current;
      if (!s.dragArm && !s.scratching) setCursor("");
    },
  });

  // Braço: arrastar até o disco para tocar, de volta ao descanso para parar
  const armHandlers = {
    ...hoverHandlers("grab"),
    onPointerDown: (e: ThreeEvent<PointerEvent>) => {
      e.stopPropagation();
      const s = sim.current;
      if (s.dragArm || s.scratching) return; // multi-touch
      (e.target as Element).setPointerCapture?.(e.pointerId);
      s.dragArm = true;
      s.dragArmTarget = s.armAngle;
      lockCamera(true);
      setCursor("grabbing");
      invalidate();
    },
    onPointerMove: (e: ThreeEvent<PointerEvent>) => {
      const s = sim.current;
      if (!s.dragArm) return;
      const p = pointerOnPlane(e, ARM_Y);
      if (!p) return;
      const theta = Math.atan2(p.x - model.arm.pivotX, p.z - model.arm.pivotZ);
      s.dragArmTarget = Math.min(geo.rest + 0.05, Math.max(geo.thetaInner - 0.04, theta));
      invalidate();
    },
    onPointerCancel: (e: ThreeEvent<PointerEvent>) => armHandlers.onPointerUp(e),
    onPointerUp: (e: ThreeEvent<PointerEvent>) => {
      const s = sim.current;
      if (!s.dragArm) return;
      (e.target as Element).releasePointerCapture?.(e.pointerId);
      s.dragArm = false;
      lockCamera(false);
      setCursor("grab");
      const r = geo.radiusAt(s.dragArmTarget);
      const L = latest.current;
      if (L.shown && s.phase === "idle" && r <= OUTER_GROOVE + 0.03 && r >= INNER_GROOVE - 0.02) {
        s.progress = clamp01((OUTER_GROOVE - r) / (OUTER_GROOVE - INNER_GROOVE));
        s.parked = false;
        s.armAngle = s.dragArmTarget;
        onPlayChange(true);
      } else {
        s.parked = true;
        onPlayChange(false);
      }
      invalidate();
    },
  };

  // Disco: arrastar = scratch (mantém a inércia ao soltar)
  const discHandlers = {
    ...hoverHandlers("grab"),
    onPointerDown: (e: ThreeEvent<PointerEvent>) => {
      e.stopPropagation();
      const s = sim.current;
      if (s.dragArm || s.scratching || s.phase !== "idle") return;
      const p = pointerOnPlane(e, RECORD_TOP);
      if (!p) return;
      (e.target as Element).setPointerCapture?.(e.pointerId);
      s.scratching = true;
      s.scratchOmega = 0;
      s.lastPointerAngle = Math.atan2(p.x - model.platter.x, p.z - model.platter.z);
      s.lastPointerTime = performance.now();
      lockCamera(true);
      setCursor("grabbing");
      invalidate();
    },
    onPointerMove: (e: ThreeEvent<PointerEvent>) => {
      const s = sim.current;
      if (!s.scratching) return;
      const p = pointerOnPlane(e, RECORD_TOP);
      if (!p) return;
      const a = Math.atan2(p.x - model.platter.x, p.z - model.platter.z);
      const d = wrap(a - s.lastPointerAngle);
      const now = performance.now();
      const dtp = Math.max(1, now - s.lastPointerTime) / 1000;
      s.rot += d;
      s.scratchOmega = damp(s.scratchOmega, -d / dtp, 12, dtp);
      s.lastPointerAngle = a;
      s.lastPointerTime = now;
      invalidate();
    },
    onPointerCancel: (e: ThreeEvent<PointerEvent>) => discHandlers.onPointerUp(e),
    onPointerUp: (e: ThreeEvent<PointerEvent>) => {
      const s = sim.current;
      if (!s.scratching) return;
      (e.target as Element).releasePointerCapture?.(e.pointerId);
      s.scratching = false;
      lockCamera(false);
      // inércia: se o gesto parou antes de soltar, não "arremessa"
      if (performance.now() - s.lastPointerTime > 90) s.scratchOmega = 0;
      s.omega = Math.max(-14, Math.min(14, s.scratchOmega));
      setCursor("grab");
      invalidate();
    },
  };

  const startHandlers = {
    ...hoverHandlers("pointer"),
    onClick: (e: ThreeEvent<MouseEvent>) => {
      e.stopPropagation();
      sim.current.btnPress = 1;
      if (latest.current.shown) onPlayChange(!latest.current.isPlaying);
      invalidate();
    },
  };
  const rpmHandlers = {
    ...hoverHandlers("pointer"),
    onClick: (e: ThreeEvent<MouseEvent>) => {
      e.stopPropagation();
      sim.current.rpmPress = 1;
      onToggleRpm();
      invalidate();
    },
  };

  const restPost = useMemo(() => {
    const d = model.arm.length * 0.62;
    return [model.arm.pivotX + Math.sin(geo.rest) * d, model.arm.pivotZ + Math.cos(geo.rest) * d] as const;
  }, [model, geo]);

  return (
    <group ref={deckRef}>
      <Plinth model={model} />
      <Platter model={model} />

      {/* Spindle */}
      <mesh position={[model.platter.x, PLATTER_TOP + 0.02, model.platter.z]} castShadow>
        <cylinderGeometry args={[0.016, 0.018, 0.06, 16]} />
        <meshStandardMaterial color="#e9e5dd" metalness={1} roughness={0.15} />
      </mesh>

      {/* Disco */}
      <group ref={recordRef} position={[model.platter.x, 0, model.platter.z]} visible={Boolean(shown)}>
        <group ref={discRef}>
          <mesh position={[0, PLATTER_TOP + RECORD_THICK / 2, 0]} castShadow receiveShadow {...discHandlers}>
            <cylinderGeometry args={[1, 1, RECORD_THICK, 128, 1]} />
            <meshStandardMaterial attach="material-0" color="#0d0d0d" roughness={0.5} />
            <meshStandardMaterial
              attach="material-1"
              map={groove.map}
              roughnessMap={groove.rough}
              roughness={0.34}
              metalness={0.45}
              envMapIntensity={2.4}
            />
            <meshStandardMaterial attach="material-2" map={groove.map} roughness={0.4} metalness={0.3} />
          </mesh>
          {labelTex && (
            <mesh position={[0, RECORD_TOP + 0.0008, 0]} rotation={[-Math.PI / 2, 0, 0]} receiveShadow>
              <circleGeometry args={[0.34, 64]} />
              <meshStandardMaterial map={labelTex} roughness={0.75} />
            </mesh>
          )}
        </group>
      </group>

      {/* Braço */}
      <group position={[model.arm.pivotX, 0, model.arm.pivotZ]}>
        <mesh position={[0, 0.05, 0]} castShadow receiveShadow>
          <cylinderGeometry args={[0.19, 0.2, 0.1, 40]} />
          <meshStandardMaterial color={model.id === "suitcase" ? "#d9cfbd" : "#2a2a2c"} metalness={0.6} roughness={0.35} />
        </mesh>
        <mesh position={[0, 0.17, 0]} castShadow>
          <cylinderGeometry args={[0.045, 0.05, 0.16, 20]} />
          <meshStandardMaterial color={model.arm.color} metalness={model.arm.metalness} roughness={model.arm.roughness} />
        </mesh>
        <group ref={armYawRef} position={[0, ARM_Y, 0]}>
          <group ref={armLiftRef}>
            <Tonearm model={model} handlers={armHandlers} />
          </group>
        </group>
      </group>

      {/* Descanso do braço */}
      <mesh position={[restPost[0], (ARM_Y - 0.03) / 2, restPost[1]]} castShadow>
        <cylinderGeometry args={[0.03, 0.035, ARM_Y - 0.03, 16]} />
        <meshStandardMaterial color="#1b1b1b" roughness={0.6} />
      </mesh>

      {/* Start/Stop */}
      <group position={[model.controls.startX, 0, model.controls.startZ]}>
        <group ref={startBtnRef}>
          <mesh position={[0, 0.025, 0]} castShadow {...startHandlers}>
            {model.controls.style === "square" ? (
              <boxGeometry args={[0.3, 0.05, 0.22]} />
            ) : (
              <cylinderGeometry args={[0.13, 0.13, 0.05, 40]} />
            )}
            <meshStandardMaterial color="#d6d1c8" metalness={0.85} roughness={0.28} />
          </mesh>
        </group>
        <mesh position={[model.controls.style === "square" ? 0.22 : 0.2, 0.012, 0]}>
          <sphereGeometry args={[0.022, 16, 16]} />
          <meshStandardMaterial ref={ledRef} color={model.led} emissive={model.led} emissiveIntensity={0.2} toneMapped={false} />
        </mesh>
      </group>

      {/* 33/45 */}
      <group position={[model.controls.rpmX, 0, model.controls.rpmZ]}>
        <group ref={rpmBtnRef}>
          <mesh position={[0, 0.02, 0]} castShadow {...rpmHandlers}>
            <boxGeometry args={[0.22, 0.04, 0.12]} />
            <meshStandardMaterial color="#26262a" metalness={0.5} roughness={0.4} />
          </mesh>
        </group>
        <mesh position={[-0.06, 0.005, -0.1]}>
          <sphereGeometry args={[0.016, 12, 12]} />
          <meshStandardMaterial ref={rpmLed33} color={model.led} emissive={model.led} toneMapped={false} />
        </mesh>
        <mesh position={[0.06, 0.005, -0.1]}>
          <sphereGeometry args={[0.016, 12, 12]} />
          <meshStandardMaterial ref={rpmLed45} color={model.led} emissive={model.led} toneMapped={false} />
        </mesh>
      </group>
    </group>
  );
}

/* ------------------------------- Peças ------------------------------------ */

type Handlers = Record<string, (e: never) => void>;

function Tonearm({ model, handlers }: { model: TurntableModel; handlers: Handlers }) {
  const L = model.arm.length;
  const mat = (
    <meshStandardMaterial color={model.arm.color} metalness={model.arm.metalness} roughness={model.arm.roughness} />
  );
  const sCurve = useMemo(() => {
    if (model.arm.kind !== "s-shape") return null;
    const pts = [
      new THREE.Vector3(0, 0, -0.05),
      new THREE.Vector3(0, 0, 0.45),
      new THREE.Vector3(-0.1, 0, 0.85),
      new THREE.Vector3(0.06, 0, 1.25),
      new THREE.Vector3(0.02, 0, L - 0.2),
    ];
    return new THREE.CatmullRomCurve3(pts);
  }, [model.arm.kind, L]);

  // cartucho alinhado para a agulha tocar o disco quando lift = 0
  const stylusDrop = ARM_Y - RECORD_TOP;

  return (
    <group {...(handlers as object)}>
      {/* contrapeso */}
      <mesh position={[0, 0, -0.32]} rotation={[Math.PI / 2, 0, 0]} castShadow>
        <cylinderGeometry args={[0.085, 0.085, 0.2, 32]} />
        <meshStandardMaterial color="#3a3a3d" metalness={0.9} roughness={0.3} />
      </mesh>
      <mesh position={[0, 0, -0.14]} rotation={[Math.PI / 2, 0, 0]} castShadow>
        <cylinderGeometry args={[0.02, 0.02, 0.2, 12]} />
        {mat}
      </mesh>
      {/* tubo */}
      {sCurve ? (
        <mesh castShadow>
          <tubeGeometry args={[sCurve, 64, 0.022, 12, false]} />
          {mat}
        </mesh>
      ) : (
        <mesh position={[0, 0, (L - 0.2) / 2]} rotation={[Math.PI / 2, 0, 0]} castShadow>
          <cylinderGeometry args={[0.022, 0.022, L - 0.2, 16]} />
          {mat}
        </mesh>
      )}
      {/* headshell + cartucho */}
      <group position={[0, 0, L - 0.1]} rotation={[0, -0.38, 0]}>
        <mesh position={[0, -0.012, 0]} castShadow>
          <boxGeometry args={[0.1, 0.02, 0.24]} />
          <meshStandardMaterial color={model.id === "dj" ? "#111" : "#1d1d1f"} metalness={0.5} roughness={0.35} />
        </mesh>
        <mesh position={[0.07, -0.004, -0.04]} castShadow>
          <boxGeometry args={[0.05, 0.008, 0.02]} />
          {mat}
        </mesh>
        <mesh position={[0, -0.022 - (stylusDrop - 0.04) / 2, 0.02]} castShadow>
          <boxGeometry args={[0.06, stylusDrop - 0.04, 0.1]} />
          <meshStandardMaterial color={model.led} roughness={0.4} />
        </mesh>
        <mesh position={[0, -stylusDrop + 0.012, 0.045]}>
          <coneGeometry args={[0.006, 0.02, 8]} />
          <meshStandardMaterial color="#ddd" metalness={1} roughness={0.2} />
        </mesh>
      </group>
    </group>
  );
}

function Plinth({ model }: { model: TurntableModel }) {
  const p = model.plinth;
  const wood = useMemo(() => (p.kind === "wood" ? getWoodTexture(p.color, p.colorDark) : null), [p]);

  let material: ReactElement;
  if (p.kind === "wood") {
    material = <meshStandardMaterial key="wood" map={wood} color="#ffffff" roughness={p.roughness} metalness={0} />;
  } else if (p.kind === "acrylic") {
    material = (
      <meshPhysicalMaterial
        key="acrylic"
        color={p.color}
        transparent
        opacity={0.32}
        roughness={0.04}
        clearcoat={1}
        clearcoatRoughness={0.05}
        depthWrite={false}
      />
    );
  } else {
    material = <meshStandardMaterial key={p.kind} color={p.color} roughness={p.roughness} metalness={p.metalness} />;
  }

  return (
    <group>
      <RoundedBox args={[p.w, p.h, p.d]} radius={p.radius} smoothness={4} position={[0, -p.h / 2, 0]} receiveShadow castShadow>
        {material}
      </RoundedBox>

      {/* Tampo escuro do deck (madeira/metal) */}
      {p.kind === "wood" && (
        <mesh position={[0, 0.002, 0]} rotation={[-Math.PI / 2, 0, 0]} receiveShadow>
          <planeGeometry args={[p.w - 0.18, p.d - 0.18]} />
          <meshStandardMaterial color="#1d1a18" roughness={0.6} metalness={0.2} />
        </mesh>
      )}

      {/* Acrílico: módulo do motor visível */}
      {p.kind === "acrylic" && (
        <mesh position={[model.platter.x, -p.h / 2, model.platter.z]}>
          <cylinderGeometry args={[0.35, 0.35, p.h * 0.8, 32]} />
          <meshStandardMaterial color="#2a2c2e" metalness={0.7} roughness={0.3} />
        </mesh>
      )}

      {/* Pés */}
      {model.extras.feet &&
        [
          [-1, -1],
          [1, -1],
          [-1, 1],
          [1, 1],
        ].map(([sx, sz]) => (
          <mesh key={`${sx}${sz}`} position={[sx * (p.w / 2 - 0.3), -p.h - 0.04, sz * (p.d / 2 - 0.3)]} castShadow>
            <cylinderGeometry args={[0.16, 0.18, 0.08, 24]} />
            <meshStandardMaterial color="#141414" metalness={0.6} roughness={0.35} />
          </mesh>
        ))}

      {/* DJ: pitch fader + target light */}
      {model.extras.pitchFader && (
        <group position={[p.w / 2 - 0.26, 0, 0.35]}>
          <mesh position={[0, 0.004, 0]} rotation={[-Math.PI / 2, 0, 0]}>
            <planeGeometry args={[0.08, 1.1]} />
            <meshStandardMaterial color="#0c0c0c" roughness={0.9} />
          </mesh>
          <mesh position={[0, 0.03, 0.05]} castShadow>
            <boxGeometry args={[0.18, 0.06, 0.1]} />
            <meshStandardMaterial color="#d8d8da" metalness={0.8} roughness={0.3} />
          </mesh>
        </group>
      )}
      {model.extras.targetLight && (
        <mesh position={[model.platter.x - 0.95, 0.12, model.platter.z + 0.62]} castShadow>
          <cylinderGeometry args={[0.035, 0.04, 0.24, 16]} />
          <meshStandardMaterial color="#cfcfd2" metalness={1} roughness={0.25} />
        </mesh>
      )}

      {/* Maleta: tampa aberta + alto-falante + fechos */}
      {model.extras.lid && (
        <group position={[0, 0, -p.d / 2]} rotation={[-1.32, 0, 0]}>
          <RoundedBox args={[p.w, p.d * 0.92, 0.2]} radius={0.1} smoothness={4} position={[0, p.d * 0.46, -0.1]} castShadow>
            <meshStandardMaterial color={p.color} roughness={0.85} />
          </RoundedBox>
          <mesh position={[0, p.d * 0.46, 0.002]}>
            <planeGeometry args={[p.w - 0.24, p.d * 0.92 - 0.24]} />
            <meshStandardMaterial color="#efe6d4" roughness={0.95} side={THREE.DoubleSide} />
          </mesh>
        </group>
      )}
      {model.extras.speaker && (
        <group position={[0.3, -p.h / 2, p.d / 2 + 0.001]}>
          <mesh>
            <circleGeometry args={[0.2, 48]} />
            <meshStandardMaterial color="#1b1b1b" roughness={0.95} />
          </mesh>
          <mesh position={[0, 0, 0.001]}>
            <ringGeometry args={[0.2, 0.235, 48]} />
            <meshStandardMaterial color="#d9cfbd" metalness={0.6} roughness={0.35} />
          </mesh>
        </group>
      )}
      {model.extras.lid &&
        [-1, 1].map((sx) => (
          <mesh key={sx} position={[sx * (p.w / 2 - 0.5), -p.h * 0.3, p.d / 2 + 0.03]} castShadow>
            <boxGeometry args={[0.24, 0.12, 0.06]} />
            <meshStandardMaterial color="#d9cfbd" metalness={0.85} roughness={0.25} />
          </mesh>
        ))}
    </group>
  );
}

function Platter({ model }: { model: TurntableModel }) {
  const pl = model.platter;
  const dots = useMemo(() => {
    if (pl.kind !== "strobe") return null;
    const geo = new THREE.SphereGeometry(0.012, 6, 6);
    const mat = new THREE.MeshStandardMaterial({ color: "#f5f5f5", metalness: 1, roughness: 0.15 });
    const rows = 3;
    const per = 120;
    const mesh = new THREE.InstancedMesh(geo, mat, rows * per);
    const m4 = new THREE.Matrix4();
    let i = 0;
    for (let r = 0; r < rows; r++) {
      for (let k = 0; k < per; k++) {
        const a = (k / per) * TAU + r * 0.01;
        m4.makeTranslation(Math.sin(a) * (pl.radius + 0.004), 0.05 + r * 0.025, Math.cos(a) * (pl.radius + 0.004));
        mesh.setMatrixAt(i++, m4);
      }
    }
    return mesh;
  }, [pl.kind, pl.radius]);

  const isAcrylic = pl.kind === "acrylic";
  return (
    <group position={[pl.x, 0, pl.z]}>
      <mesh position={[0, PLATTER_TOP / 2, 0]} castShadow receiveShadow>
        <cylinderGeometry args={[pl.radius, pl.radius * 0.98, PLATTER_TOP, 96]} />
        {isAcrylic ? (
          <meshPhysicalMaterial color={pl.color} transparent opacity={0.55} roughness={0.05} clearcoat={1} />
        ) : (
          <meshStandardMaterial
            color={pl.color}
            metalness={pl.kind === "rubber" ? 0.1 : 1}
            roughness={pl.kind === "rubber" ? 0.8 : 0.28}
          />
        )}
      </mesh>
      {/* Tapete */}
      {!isAcrylic && (
        <mesh position={[0, PLATTER_TOP + 0.0006, 0]} rotation={[-Math.PI / 2, 0, 0]} receiveShadow>
          <circleGeometry args={[pl.radius - 0.05, 96]} />
          <meshStandardMaterial color="#121212" roughness={0.95} />
        </mesh>
      )}
      {dots && <primitive object={dots} />}
    </group>
  );
}

/* ------------------------------- Canvas ----------------------------------- */

export default function TurntableScene(props: TurntableSceneProps) {
  const model = getModel(props.modelId);
  const shadowY = -model.plinth.h - (model.extras.feet ? 0.08 : 0) - 0.001;

  useEffect(() => () => void (document.body.style.cursor = ""), []);

  return (
    <Canvas
      className="turntable-canvas"
      frameloop="demand"
      shadows
      dpr={[1, 1.75]}
      camera={{ position: [0, 3.05, 4.15], fov: 33, near: 0.1, far: 50 }}
      gl={{ antialias: true, alpha: true, powerPreference: "high-performance" }}
      onCreated={({ gl }) => {
        gl.toneMapping = THREE.ACESFilmicToneMapping;
        gl.toneMappingExposure = 1.05;
      }}
    >
      <hemisphereLight args={["#fff6e8", "#3a2a1e", 0.55]} />
      <directionalLight
        position={[2.6, 6, 3.2]}
        intensity={2.1}
        color="#fff1df"
        castShadow
        shadow-mapSize={[1024, 1024]}
        shadow-bias={-0.0004}
        shadow-camera-left={-3}
        shadow-camera-right={3}
        shadow-camera-top={3}
        shadow-camera-bottom={-3}
        shadow-camera-near={1}
        shadow-camera-far={14}
      />
      <directionalLight position={[-4, 3, -2]} intensity={0.5} color="#c9d8ff" />

      <Environment resolution={256} frames={1}>
        <Lightformer form="rect" intensity={2.4} color="#fff3e2" position={[0, 5, 0]} rotation-x={Math.PI / 2} scale={[8, 3, 1]} />
        <Lightformer form="rect" intensity={1.2} color="#ffd9b0" position={[-5, 2, 1]} rotation-y={Math.PI / 2} scale={[6, 2, 1]} />
        <Lightformer form="rect" intensity={0.9} color="#cfe0ff" position={[5, 2, -1]} rotation-y={-Math.PI / 2} scale={[6, 2, 1]} />
        <Lightformer form="ring" intensity={1.6} color="#ffffff" position={[0, 3, 5]} scale={2} />
      </Environment>

      <Deck {...props} />

      <ContactShadows
        key={model.id}
        position={[0, shadowY, 0]}
        scale={9}
        opacity={0.55}
        blur={2.6}
        far={1.6}
        resolution={512}
        frames={1}
        color="#2a1a10"
      />

      <OrbitControls
        makeDefault
        enablePan={false}
        enableZoom={false}
        enableDamping
        dampingFactor={0.08}
        rotateSpeed={0.55}
        target={[0, -0.1, 0.15]}
        minPolarAngle={0.3}
        maxPolarAngle={1.12}
        minAzimuthAngle={-0.75}
        maxAzimuthAngle={0.75}
      />
    </Canvas>
  );
}
