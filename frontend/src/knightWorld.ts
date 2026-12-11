// The knight's world, in three.js: the renderer, the camera and the loop over the camp (campScene.ts) and the
// knight (campKnight.ts). KnightScene loads it lazily, and card.ts puts it on the card in Claude and Duet.
// Everything is built from primitives: no model files, nothing fetched.
// - update() takes what the camp shows (level, fire) and the celebration to play: a new event plays from its
//   start, over one still playing, and he sits down by himself at its end.
// - still: one frame and no loop (reduced motion, the page hidden, the scene off screen). A celebration cut
//   short that way plays from its start when the loop is back.
// - dispose() frees every geometry, material and texture, then the renderer and its context.
import {
  ACESFilmicToneMapping, type BufferGeometry, type Light, type Material, type Mesh, type Object3D, PCFShadowMap, PerspectiveCamera,
  Texture, Vector2, Vector3, WebGLRenderer,
} from "three";
import { createKit } from "./campKit";
import { buildKnight, type Gear, type Pose } from "./campKnight";
import { buildCamp } from "./campScene";
import { BOSS_RISE_MS, CELEBRATION_MS } from "./celebrations";
import type { Fire } from "./gameRules";

export type WorldState = { level: number; fire: Fire; act: "day" | "boss" | null; event?: string; still: boolean };
export type World = { update(state: WorldState): void; dispose(): void };

const BOOST: Record<Pose, number> = { rest: 1, cheer: 1.15, stand: 1, victory: 1.4 };
const TARGET = new Vector3(-0.25, 1.05, 0);
// The fire barely moves its light, so its shadows (six faces of a cube) are redrawn about 20 times a second only.
const SHADOW_S = 0.045; // every third frame at 60 Hz

export function createWorld(canvas: HTMLCanvasElement, initial: WorldState): World {
  const renderer = new WebGLRenderer({ canvas, antialias: true, powerPreference: "low-power" }); // throws without WebGL
  try {
    return worldOn(renderer, canvas, initial);
  } catch (error) {
    // Nothing half-built keeps the context: the page shows its fallback instead.
    renderer.dispose();
    renderer.forceContextLoss();
    throw error;
  }
}

function worldOn(renderer: WebGLRenderer, canvas: HTMLCanvasElement, initial: WorldState): World {
  renderer.toneMapping = ACESFilmicToneMapping;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = PCFShadowMap;
  renderer.shadowMap.autoUpdate = false;

  const gear: { o: Object3D; from: number; to: number }[] = [];
  const wear: Gear = (o, from, to = Infinity) => {
    gear.push({ o, from, to });
    return o;
  };
  const kit = createKit();
  const camp = buildCamp(kit, wear);
  const knight = buildKnight(kit, wear);
  camp.scene.add(...knight.parts);
  const camera = new PerspectiveCamera(38, 16 / 9, 0.1, 200);

  let state = initial;
  let clock = 0; // seconds of loop, the world's time
  let actAt: number | undefined; // when the celebration began, on that clock
  let pose: Pose = "rest";
  let poseAt = 0;
  let last: number | undefined;
  let shadowsAt = -1;
  let looping = false;
  let disposed = false;

  const fit = () => {
    const w = canvas.clientWidth, h = canvas.clientHeight;
    if (!w || !h) return false;
    const ratio = Math.min(window.devicePixelRatio || 1, 2);
    const size = renderer.getSize(new Vector2());
    if (size.x !== w || size.y !== h || renderer.getPixelRatio() !== ratio) {
      renderer.setPixelRatio(ratio);
      renderer.setSize(w, h, false);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
    }
    return true;
  };

  const take = (next: Pose, at: number) => {
    pose = next;
    poseAt = at;
    knight.setPose(next);
    for (const o of camp.laidDown) o.visible = next === "rest" || next === "cheer";
  };

  // The pose the celebration is in now.
  const follow = () => {
    if (actAt === undefined || !state.act) {
      if (pose !== "rest") take("rest", clock);
      return;
    }
    const ms = (clock - actAt) * 1000;
    if (ms >= CELEBRATION_MS[state.act]) {
      actAt = undefined;
      take("rest", clock);
    } else if (state.act === "day") {
      if (pose !== "cheer") take("cheer", actAt);
    } else if (ms >= BOSS_RISE_MS) {
      if (pose !== "victory") take("victory", actAt + BOSS_RISE_MS / 1000);
    } else if (pose !== "stand") {
      take("stand", actAt);
    }
  };

  const draw = (dt: number) => {
    if (!fit()) return;
    const since = clock - poseAt;
    // A still frame can't move, so it celebrates with the fire alone.
    const boost = state.still && state.act ? BOOST[state.act === "boss" ? "victory" : "cheer"] : BOOST[pose];
    camp.animate(clock);
    camp.burn(clock, dt, state.fire, boost, pose === "victory" ? since : undefined);
    knight.animate(pose, clock, since);
    const angle = 0.18 + (state.still ? 0 : Math.sin((clock * Math.PI * 2) / 22) * 0.12);
    const distance = 7.4 + (state.still ? 0 : Math.sin((clock * Math.PI * 2) / 30) * 0.25);
    camera.position.set(TARGET.x + Math.sin(angle) * distance, 2.15, TARGET.z + Math.cos(angle) * distance);
    camera.lookAt(TARGET);
    if (state.still || clock - shadowsAt >= SHADOW_S) {
      renderer.shadowMap.needsUpdate = true;
      shadowsAt = clock;
    }
    renderer.render(camp.scene, camera);
  };

  const frame = (now: number) => {
    const dt = last === undefined ? 0 : Math.min((now - last) / 1000, 0.1);
    last = now;
    clock += dt;
    follow();
    draw(dt);
  };

  const showLevel = (level: number) => {
    for (const { o, from, to } of gear) o.visible = level >= from && level <= to;
    knight.setLevel(level);
  };

  const update = (next: WorldState) => {
    if (disposed) return;
    const before = state;
    state = { ...next };
    if (next.level !== before.level) showLevel(next.level);
    if (!next.act) actAt = undefined;
    else if (next.act !== before.act || next.event !== before.event) {
      actAt = clock;
      take("rest", clock); // the next frame takes the new one's first pose
    }
    if (next.still) {
      if (looping) renderer.setAnimationLoop(null);
      looping = false;
      last = undefined;
      if (pose !== "rest") take("rest", clock);
      if (actAt !== undefined) actAt = clock;
      draw(0);
    } else if (!looping) {
      looping = true;
      last = undefined;
      if (actAt !== undefined) actAt = clock;
      renderer.setAnimationLoop(frame);
    }
  };

  showLevel(initial.level);
  if (initial.act) actAt = 0;
  take("rest", 0);
  update(initial);

  return {
    update,
    dispose() {
      if (disposed) return;
      disposed = true;
      renderer.setAnimationLoop(null);
      disposeTree(camp.scene);
      // A context that is already lost (the scene's fallback case) has no WEBGL_lose_context to call.
      const lost = renderer.getContext().isContextLost();
      renderer.dispose();
      if (!lost) renderer.forceContextLoss();
    },
  };
}

// Frees every geometry, material and texture under root, and the lights' shadow resources. Shared ones are
// collected in a Set, so each is disposed once.
function disposeTree(root: Object3D) {
  const geometries = new Set<BufferGeometry>();
  const materials = new Set<Material>();
  root.traverse((o) => {
    if ((o as Light).isLight) (o as Light).dispose();
    const m = o as Mesh;
    if (m.geometry) geometries.add(m.geometry);
    if (m.material) for (const x of Array.isArray(m.material) ? m.material : [m.material]) materials.add(x);
  });
  for (const g of geometries) g.dispose();
  for (const m of materials) {
    for (const value of Object.values(m)) if (value instanceof Texture) value.dispose();
    m.dispose();
  }
}
