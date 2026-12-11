// The knight at the campfire, in three.js: the only module that imports three, loaded lazily by
// KnightScene. Everything is built from primitives (no model files, no textures, nothing fetched): a
// dusk sky, a ground disc, a campfire (logs, stones, emissive flame cones and a flickering PointLight),
// the knight (a Group of boxes, spheres and cylinders with joints) and the props the levels bring.
// Poses are joint rotations, tweened; victory raises the sword over about 3 s. With still: true one
// frame is drawn and the loop stops (reduced motion, or the scene paused off screen). dispose() frees
// every geometry, material and texture, then the renderer and its context.
import {
  ACESFilmicToneMapping, AdditiveBlending, BackSide, BoxGeometry, BufferAttribute, BufferGeometry, CircleGeometry, Color,
  ConeGeometry, CylinderGeometry, DirectionalLight, DodecahedronGeometry, Float32BufferAttribute, Fog, Group,
  HemisphereLight, type Material, Mesh, MeshBasicMaterial, MeshStandardMaterial, type Object3D, PerspectiveCamera,
  type Light, PointLight, Points, PointsMaterial, Scene, SphereGeometry, Texture, TorusGeometry, Vector2, WebGLRenderer,
} from "three";

export type Armor = "leather" | "chain" | "scale" | "plate" | "gilded";
// event names the victory being played ("day:…", "boss:…"): a new one replays the raise.
export type WorldState = { pose: "idle" | "rest" | "victory"; event?: string; armor: Armor; props: string[]; still: boolean };
export type World = { update(state: WorldState): void; dispose(): void };

// The page's quest tokens (style.css): --quest-night, --quest-fire, --quest-gold.
const NIGHT = 0x2d3140;
const FIRE = 0xe07a2e;
const GOLD = 0xd8ab45;
const HAZE = 0x3e3140; // the dusk at the horizon, where the fog meets the sky

const mat = (color: number, roughness = 0.9, metalness = 0, extra: ConstructorParameters<typeof MeshStandardMaterial>[0] = {}) =>
  new MeshStandardMaterial({ color, roughness, metalness, flatShading: true, ...extra });

function mesh(geometry: BufferGeometry, material: Material, x = 0, y = 0, z = 0): Mesh {
  const m = new Mesh(geometry, material);
  m.position.set(x, y, z);
  return m;
}

// ---------- the knight ----------

type Joints = {
  hipY: number; lean: number; head: number; turn: number;
  armR: number; armRz: number; grip: number; armL: number; armLz: number;
  thighL: number; thighR: number; kneeL: number; kneeR: number;
};

// x rotations swing a hanging limb forward when negative; the right arm hangs at -x, the left at +x.
const POSES: Record<WorldState["pose"], Joints> = {
  // On the road: standing at ease, sword lowered, shield in front.
  idle: { hipY: 0.52, lean: 0.03, head: 0.06, turn: 0.15, armR: -0.3, armRz: -0.08, grip: -1.15, armL: -0.55, armLz: 0.12,
    thighL: 0, thighR: 0, kneeL: 0, kneeR: 0 },
  // Sitting on the log by the fire, leaning in, sword planted, looking at the flames.
  rest: { hipY: 0.25, lean: 0.22, head: 0.28, turn: 0.1, armR: -0.95, armRz: -0.05, grip: -0.55, armL: -0.85, armLz: 0.05,
    thighL: -1.45, thighR: -1.35, kneeL: 1.5, kneeR: 1.4 },
  // Victory: chest out, looking up, the sword raised high.
  victory: { hipY: 0.52, lean: -0.08, head: -0.3, turn: 0, armR: -2.95, armRz: -0.18, grip: 0.05, armL: -0.7, armLz: 0.35,
    thighL: -0.08, thighR: 0.08, kneeL: 0.05, kneeR: 0 },
};

// Metal with no environment map to reflect looks black, so metalness stays at or under 0.5.
type Tier = { color: number; metalness: number; roughness: number; shield: number; trim: number; trimMetal: number };
const TIERS: Record<Armor, Tier> = {
  leather: { color: 0x7b5233, metalness: 0, roughness: 0.85, shield: 0x6e4b2a, trim: 0x55575c, trimMetal: 0.6 },
  chain: { color: 0x8e939b, metalness: 0.35, roughness: 0.6, shield: 0x2f4c7c, trim: 0x8e939b, trimMetal: 0.35 },
  scale: { color: 0x9a8550, metalness: 0.4, roughness: 0.5, shield: 0x2f4c7c, trim: 0xa08a50, trimMetal: 0.4 },
  plate: { color: 0xc3c9d2, metalness: 0.45, roughness: 0.4, shield: 0x2f4c7c, trim: 0xc3c9d2, trimMetal: 0.45 },
  gilded: { color: GOLD, metalness: 0.5, roughness: 0.35, shield: 0x7a1f2b, trim: GOLD, trimMetal: 0.5 },
};

function buildKnight() {
  const armor = mat(0x7b5233);
  const cloth = mat(0x3c3a46);
  const leather = mat(0x4a3020);
  const skin = mat(0xd9a77c, 0.8);
  const slit = mat(0x111111);
  const steel = mat(0xd3d8df, 0.35, 0.5);
  const trim = mat(0x55575c, 0.45, 0.35);
  const shieldFace = mat(0x6e4b2a, 0.8);
  const plumeRed = mat(0xb3262e, 0.8);

  const root = new Group();
  const hips = new Group();
  root.add(hips);

  // Legs: a thigh from the hip and a shin from the knee, each hanging down.
  const leg = (side: number) => {
    const thigh = new Group();
    thigh.position.set(side * 0.085, 0, 0);
    thigh.add(mesh(new BoxGeometry(0.11, 0.27, 0.12), cloth, 0, -0.135, 0));
    const knee = new Group();
    knee.position.set(0, -0.27, 0);
    knee.add(mesh(new BoxGeometry(0.1, 0.25, 0.11), armor, 0, -0.125, 0));
    knee.add(mesh(new BoxGeometry(0.11, 0.06, 0.18), leather, 0, -0.24, 0.035)); // boot
    thigh.add(knee);
    hips.add(thigh);
    return { thigh, knee };
  };
  const legL = leg(1);
  const legR = leg(-1);

  const torso = new Group();
  hips.add(torso);
  torso.add(mesh(new BoxGeometry(0.34, 0.42, 0.21), armor, 0, 0.21, 0));
  torso.add(mesh(new BoxGeometry(0.35, 0.05, 0.22), leather, 0, 0.03, 0)); // belt
  torso.add(mesh(new BoxGeometry(0.3, 0.12, 0.2), cloth, 0, -0.02, 0)); // tunic skirt

  const head = new Group();
  head.position.set(0, 0.44, 0);
  torso.add(head);
  head.add(mesh(new SphereGeometry(0.1, 10, 8), skin, 0, 0.1, 0));
  // leather and chain: a cap (leather, then a mail coif); scale and up: a great helm with a visor slit.
  const cap = mesh(new SphereGeometry(0.108, 12, 6, 0, Math.PI * 2, 0, Math.PI / 2), armor, 0, 0.11, 0);
  const greatHelm = new Group();
  greatHelm.add(mesh(new CylinderGeometry(0.115, 0.118, 0.2, 12), armor, 0, 0.1, 0));
  greatHelm.add(mesh(new SphereGeometry(0.115, 12, 5, 0, Math.PI * 2, 0, Math.PI / 2), armor, 0, 0.2, 0));
  greatHelm.add(mesh(new BoxGeometry(0.16, 0.018, 0.03), slit, 0, 0.12, 0.108));
  const plume = mesh(new SphereGeometry(0.06, 8, 6), plumeRed, 0, 0.33, -0.05);
  plume.scale.set(0.55, 1.3, 1.9);
  plume.rotation.x = -0.5;
  greatHelm.add(plume);
  head.add(cap, greatHelm);

  const shoulder = (side: number) => {
    const arm = new Group();
    arm.position.set(side * 0.215, 0.38, 0);
    arm.add(mesh(new BoxGeometry(0.09, 0.38, 0.1), armor, 0, -0.17, 0));
    arm.add(mesh(new SphereGeometry(0.05, 8, 6), leather, 0, -0.39, 0)); // gauntlet
    torso.add(arm);
    return arm;
  };
  const armR = shoulder(-1);
  const armL = shoulder(1);
  const pauldrons = [-1, 1].map((side) => {
    const p = mesh(new SphereGeometry(0.085, 10, 5, 0, Math.PI * 2, 0, Math.PI / 2), armor, side * 0.215, 0.38, 0);
    p.scale.set(1, 0.8, 1.05);
    torso.add(p);
    return p;
  });

  // The sword in the right hand: its blade along -y, the arm's own line when the grip is straight.
  const grip = new Group();
  grip.position.set(0, -0.39, 0);
  armR.add(grip);
  grip.add(mesh(new CylinderGeometry(0.016, 0.016, 0.1, 6), leather, 0, 0, 0));
  grip.add(mesh(new SphereGeometry(0.024, 6, 5), trim, 0, 0.06, 0));
  grip.add(mesh(new BoxGeometry(0.15, 0.025, 0.035), trim, 0, -0.055, 0));
  grip.add(mesh(new BoxGeometry(0.036, 0.44, 0.012), steel, 0, -0.29, 0));
  const tip = mesh(new ConeGeometry(0.0255, 0.05, 4), steel, 0, -0.535, 0);
  tip.rotation.set(Math.PI, Math.PI / 4, 0);
  grip.add(tip);

  // The shield on the left forearm, facing forward.
  const shield = new Group();
  shield.position.set(0.03, -0.27, 0.09);
  shield.rotation.x = Math.PI / 2;
  shield.add(mesh(new CylinderGeometry(0.17, 0.17, 0.03, 16), shieldFace));
  const rim = mesh(new TorusGeometry(0.168, 0.014, 5, 20), trim, 0, 0.016, 0);
  rim.rotation.x = Math.PI / 2;
  shield.add(rim, mesh(new SphereGeometry(0.035, 8, 5, 0, Math.PI * 2, 0, Math.PI / 2), trim, 0, 0.015, 0));
  armL.add(shield);

  const joints: Joints = { ...POSES.idle };
  const apply = (j: Joints, bob: number) => {
    hips.position.y = j.hipY + bob;
    torso.rotation.x = j.lean;
    head.rotation.set(j.head, j.turn, 0);
    armR.rotation.set(j.armR, 0, j.armRz);
    grip.rotation.x = j.grip;
    armL.rotation.set(j.armL, 0, j.armLz);
    legL.thigh.rotation.x = j.thighL;
    legR.thigh.rotation.x = j.thighR;
    legL.knee.rotation.x = j.kneeL;
    legR.knee.rotation.x = j.kneeR;
  };

  const setArmor = (tier: Armor) => {
    const t = TIERS[tier] ?? TIERS.leather;
    armor.color.setHex(t.color);
    armor.metalness = t.metalness;
    armor.roughness = t.roughness;
    shieldFace.color.setHex(t.shield);
    trim.color.setHex(t.trim);
    trim.metalness = t.trimMetal;
    const helmed = tier === "scale" || tier === "plate" || tier === "gilded";
    cap.visible = !helmed;
    greatHelm.visible = helmed;
    plume.visible = tier === "gilded";
    for (const p of pauldrons) p.visible = tier !== "leather";
  };

  return { root, joints, apply, setArmor, breathe: torso };
}

// ---------- the campfire ----------

function buildFire() {
  const group = new Group();
  const wood = mat(0x5a3a22);
  const char = mat(0x2a1d15);
  const stone = mat(0x6b6a66, 1);
  for (let i = 0; i < 4; i++) {
    const log = mesh(new CylinderGeometry(0.045, 0.05, 0.52, 7), i % 2 ? wood : char, 0, 0.06, 0);
    log.rotation.set(Math.PI / 2 - 0.35, (i * Math.PI) / 4, 0);
    group.add(log);
  }
  for (let i = 0; i < 9; i++) {
    const a = (i / 9) * Math.PI * 2;
    const s = mesh(new DodecahedronGeometry(0.075, 0), stone, Math.cos(a) * 0.34, 0.04, Math.sin(a) * 0.34);
    s.rotation.set(a, a * 2, 0);
    s.scale.set(1, 0.7, 1);
    group.add(s);
  }
  const flameMat = (color: number, opacity: number) => new MeshStandardMaterial({
    color: 0x000000, emissive: color, emissiveIntensity: 1.25, transparent: true, opacity, depthWrite: false, flatShading: true,
  });
  const flames = [
    { r: 0.17, h: 0.46, m: flameMat(0xd4561c, 0.85), x: 0, z: 0, phase: 0 },
    { r: 0.11, h: 0.36, m: flameMat(FIRE, 0.9), x: 0.05, z: 0.03, phase: 1.7 },
    { r: 0.07, h: 0.26, m: flameMat(0xffb347, 0.95), x: -0.03, z: 0.04, phase: 3.1 },
  ].map((f) => {
    const cone = mesh(new ConeGeometry(f.r, f.h, 7), f.m, f.x, 0.08 + f.h / 2, f.z);
    group.add(cone);
    return { cone, ...f };
  });

  // A soft warm pool on the ground: a disc whose vertex colours fade out from the middle.
  const poolGeo = new CircleGeometry(1.5, 32);
  const count = poolGeo.attributes.position.count;
  const colors = new Float32Array(count * 4);
  const warm = new Color(FIRE);
  const pos = poolGeo.attributes.position;
  for (let i = 0; i < count; i++) {
    const d = Math.min(1, Math.hypot(pos.getX(i), pos.getY(i)) / 1.5);
    colors.set([warm.r, warm.g, warm.b, 0.35 * (1 - d) ** 2], i * 4);
  }
  poolGeo.setAttribute("color", new BufferAttribute(colors, 4));
  const poolMat = new MeshBasicMaterial({ vertexColors: true, transparent: true, depthWrite: false, blending: AdditiveBlending });
  const pool = mesh(poolGeo, poolMat, 0, 0.004, 0);
  pool.rotation.x = -Math.PI / 2;
  group.add(pool);

  const light = new PointLight(0xffa25a, 2.4, 0, 2);
  light.position.set(0, 0.45, 0);
  group.add(light);

  const flicker = (t: number) => {
    const n = Math.sin(t * 7.3) * 0.5 + Math.sin(t * 13.1 + 1.3) * 0.3 + Math.sin(t * 23.7 + 0.4) * 0.2;
    light.intensity = 2.4 * (1 + 0.14 * n);
    poolMat.opacity = 0.9 + 0.1 * n;
    for (const f of flames) {
      const s = 1 + 0.13 * Math.sin(t * 9 + f.phase) + 0.06 * Math.sin(t * 21 + f.phase * 2);
      f.cone.scale.set(1 - 0.05 * (s - 1), s, 1 - 0.05 * (s - 1));
      f.cone.position.y = 0.08 + (f.h * s) / 2;
      f.cone.rotation.z = 0.06 * Math.sin(t * 3.1 + f.phase);
      f.cone.rotation.y = t * 0.6 + f.phase;
    }
  };
  return { group, flicker };
}

// ---------- the props, one per 5 levels ----------

type Animate = (t: number) => void;

// Where each prop stands, around and behind the fire (the knight sits front left, the camera in front).
const SLOTS: [number, number, number][] = [
  [0.95, -0.95, -0.3], // banner
  [1.15, 0.5, 0.4], // woodpile
  [-1.6, -1.5, 0.5], // tent
  [-0.55, -0.75, 0], // lantern
  [1.85, -1.9, -0.9], // horse
  [-2.6, -2.6, 0.3], // standing stone
  [1.6, -0.3, 0.2], // war drum
  [0.9, -3.0, -0.3], // forge
  [-3.6, -5.0, 0], // tower
  [-0.3, -2.4, 0.25], // dragon skull
];
const ORDER = ["banner", "woodpile", "tent", "lantern", "horse", "standing stone", "war drum", "forge", "tower", "dragon skull"];

function propMaterials() {
  return {
    wood: mat(0x6b4a2b), dark: mat(0x3b2a1e), cloth: mat(0x8c2f2f, 0.85), canvas: mat(0xb9a98a), stone: mat(0x7d7c78, 1),
    bone: mat(0xd8cfb8, 0.8), iron: mat(0x55585e, 0.55, 0.4), horse: mat(0x6e4a2f), mane: mat(0x2a1e17), drum: mat(0xc8b48c, 0.8),
    glow: new MeshStandardMaterial({ color: 0x000000, emissive: 0xffc061, emissiveIntensity: 1.6, flatShading: true }),
    gold: mat(GOLD, 0.35, 0.5),
  };
}
type PropMats = ReturnType<typeof propMaterials>;

function buildProp(kind: string, m: PropMats, animate: Animate[]): Object3D {
  const g = new Group();
  switch (kind) {
    case "banner": {
      g.add(mesh(new CylinderGeometry(0.02, 0.025, 1.2, 6), m.wood, 0, 0.6, 0));
      g.add(mesh(new SphereGeometry(0.035, 6, 4), m.gold, 0, 1.22, 0));
      const flag = new Group();
      flag.position.set(0.02, 1.1, 0);
      flag.add(mesh(new BoxGeometry(0.34, 0.24, 0.01), m.cloth, 0.17, -0.12, 0));
      g.add(flag);
      animate.push((t) => { flag.rotation.y = 0.25 * Math.sin(t * 1.3); });
      break;
    }
    case "woodpile":
      for (let i = 0; i < 6; i++) {
        const row = i < 3 ? 0 : i < 5 ? 1 : 2;
        const col = i < 3 ? i : i < 5 ? i - 3 : 0;
        const log = mesh(new CylinderGeometry(0.06, 0.06, 0.5, 7), i % 2 ? m.wood : m.dark, (col - (row === 0 ? 1 : row === 1 ? 0.5 : 0)) * 0.13, 0.06 + row * 0.11, 0);
        log.rotation.x = Math.PI / 2;
        g.add(log);
      }
      break;
    case "tent": {
      // A triangular prism lying along x with one edge up: an A-frame tent.
      const shape = new CylinderGeometry(0.42, 0.42, 0.9, 3, 1).rotateZ(Math.PI / 2).rotateX(-Math.PI / 2);
      g.add(mesh(shape, m.canvas, 0, 0.21, 0));
      g.add(mesh(new BoxGeometry(0.02, 0.6, 0.02), m.wood, 0, 0.3, 0.46));
      break;
    }
    case "lantern": {
      g.add(mesh(new CylinderGeometry(0.015, 0.02, 0.6, 5), m.iron, 0, 0.3, 0));
      const lamp = mesh(new BoxGeometry(0.08, 0.1, 0.08), m.glow, 0, 0.66, 0);
      g.add(lamp, mesh(new ConeGeometry(0.07, 0.06, 4), m.iron, 0, 0.74, 0));
      animate.push((t) => { (lamp.material as MeshStandardMaterial).emissiveIntensity = 1.5 + 0.15 * Math.sin(t * 5.7); });
      break;
    }
    case "horse": {
      g.add(mesh(new BoxGeometry(0.62, 0.26, 0.24), m.horse, 0, 0.55, 0));
      for (const [x, z] of [[0.24, 0.08], [0.24, -0.08], [-0.24, 0.08], [-0.24, -0.08]]) {
        g.add(mesh(new BoxGeometry(0.07, 0.44, 0.07), m.horse, x, 0.22, z));
      }
      const neck = new Group();
      neck.position.set(0.28, 0.62, 0);
      const n = mesh(new BoxGeometry(0.14, 0.34, 0.14), m.horse, 0, 0.15, 0);
      neck.add(n, mesh(new BoxGeometry(0.3, 0.13, 0.13), m.horse, 0.1, 0.33, 0), mesh(new BoxGeometry(0.04, 0.3, 0.05), m.mane, -0.07, 0.17, 0));
      neck.rotation.z = -0.5;
      g.add(neck);
      const tail = mesh(new BoxGeometry(0.05, 0.3, 0.05), m.mane, -0.33, 0.5, 0);
      tail.rotation.z = -0.3;
      g.add(tail);
      animate.push((t) => {
        neck.rotation.z = -0.5 - 0.06 * Math.sin(t * 0.7);
        tail.rotation.z = -0.3 + 0.08 * Math.sin(t * 1.9);
      });
      break;
    }
    case "standing stone": {
      const s = mesh(new BoxGeometry(0.34, 1.1, 0.22), m.stone, 0, 0.55, 0);
      s.rotation.z = 0.05;
      g.add(s, mesh(new DodecahedronGeometry(0.12, 0), m.stone, 0.28, 0.06, 0.1));
      break;
    }
    case "war drum":
      g.add(mesh(new CylinderGeometry(0.2, 0.2, 0.3, 12), m.cloth, 0, 0.15, 0));
      g.add(mesh(new CylinderGeometry(0.205, 0.205, 0.02, 12), m.drum, 0, 0.31, 0));
      for (const x of [-0.06, 0.08]) {
        const stick = mesh(new CylinderGeometry(0.01, 0.012, 0.28, 5), m.wood, x, 0.36, 0.05);
        stick.rotation.set(0.3, 0, x * 8);
        g.add(stick);
      }
      break;
    case "forge":
      g.add(mesh(new BoxGeometry(0.5, 0.34, 0.4), m.stone, 0, 0.17, 0));
      g.add(mesh(new BoxGeometry(0.34, 0.04, 0.26), m.glow, 0, 0.35, 0));
      g.add(mesh(new BoxGeometry(0.1, 0.18, 0.1), m.iron, 0.48, 0.09, 0.05));
      g.add(mesh(new BoxGeometry(0.26, 0.07, 0.1), m.iron, 0.48, 0.21, 0.05)); // anvil
      break;
    case "tower":
      g.add(mesh(new CylinderGeometry(0.42, 0.5, 2.2, 10), m.stone, 0, 1.1, 0));
      g.add(mesh(new ConeGeometry(0.56, 0.7, 10), m.cloth, 0, 2.55, 0));
      g.add(mesh(new BoxGeometry(0.1, 0.18, 0.04), m.glow, 0, 1.6, 0.44));
      break;
    case "dragon skull": {
      const skull = mesh(new SphereGeometry(0.22, 8, 6), m.bone, 0, 0.18, 0);
      skull.scale.set(1, 0.8, 1.3);
      g.add(skull, mesh(new BoxGeometry(0.22, 0.1, 0.36), m.bone, 0, 0.1, 0.3));
      for (const side of [-1, 1]) {
        const horn = mesh(new ConeGeometry(0.05, 0.36, 6), m.bone, side * 0.15, 0.34, -0.14);
        horn.rotation.set(-0.9, 0, side * -0.5);
        g.add(horn, mesh(new SphereGeometry(0.04, 6, 4), m.dark, side * 0.1, 0.24, 0.2));
      }
      break;
    }
  }
  return g;
}

function buildProps(names: string[], m: PropMats, animate: Animate[]): Group {
  const group = new Group();
  names.forEach((name, i) => {
    const kind = name.replace(/ [IVXLCDM]+$/, "");
    const at = ORDER.indexOf(kind);
    if (at < 0) return; // a prop this page doesn't know: nothing rather than a guess
    const lap = Math.floor(i / ORDER.length);
    const [x, z, ry] = SLOTS[at];
    const prop = buildProp(kind, m, animate);
    // A second lap of props stands further out and a little round the circle.
    const spread = 1 + 0.45 * lap;
    const turn = lap * 0.35 * (x >= 0 ? 1 : -1);
    prop.position.set((x * Math.cos(turn) - z * Math.sin(turn)) * spread, 0, (x * Math.sin(turn) + z * Math.cos(turn)) * spread);
    prop.rotation.y = ry;
    group.add(prop);
  });
  return group;
}

// ---------- sky and ground ----------

function buildSky(): Object3D[] {
  const skyGeo = new SphereGeometry(20, 24, 12);
  const top = new Color(0x141826), mid = new Color(NIGHT), low = new Color(HAZE);
  const p = skyGeo.attributes.position;
  const colors: number[] = [];
  const c = new Color();
  for (let i = 0; i < p.count; i++) {
    const h = p.getY(i) / 20; // -1..1
    if (h < 0.05) c.copy(low);
    else if (h < 0.35) c.copy(low).lerp(mid, (h - 0.05) / 0.3);
    else c.copy(mid).lerp(top, Math.min(1, (h - 0.35) / 0.5));
    colors.push(c.r, c.g, c.b);
  }
  skyGeo.setAttribute("color", new Float32BufferAttribute(colors, 3));
  const sky = new Mesh(skyGeo, new MeshBasicMaterial({ vertexColors: true, side: BackSide, fog: false, depthWrite: false }));

  // Stars from a fixed little generator, so every visit shows the same sky.
  let seed = 7;
  const rnd = () => ((seed = (seed * 16807) % 2147483647) - 1) / 2147483646;
  const stars: number[] = [];
  for (let i = 0; i < 90; i++) {
    const a = rnd() * Math.PI * 2, h = 0.25 + rnd() * 0.7;
    const r = Math.sqrt(1 - h * h) * 18;
    stars.push(Math.cos(a) * r, h * 18, Math.sin(a) * r);
  }
  const starGeo = new BufferGeometry();
  starGeo.setAttribute("position", new Float32BufferAttribute(stars, 3));
  const starPoints = new Points(starGeo, new PointsMaterial({ color: 0xfff1d0, size: 1.6, sizeAttenuation: false, fog: false, transparent: true, opacity: 0.8 }));

  const moon = mesh(new SphereGeometry(0.5, 16, 10), new MeshBasicMaterial({ color: 0xf3e6c4, fog: false }), -7, 7.5, -14);

  const ground = mesh(new CircleGeometry(7, 40), mat(0x3a4434, 1), 0, 0, 0);
  ground.rotation.x = -Math.PI / 2;
  const dirt = mesh(new CircleGeometry(1.05, 24), mat(0x3f3428, 1), 0, 0.002, 0);
  dirt.rotation.x = -Math.PI / 2;
  return [sky, starPoints, moon, ground, dirt];
}

// ---------- the world ----------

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
  renderer.toneMappingExposure = 1.15;
  renderer.setClearColor(NIGHT);

  const scene = new Scene();
  scene.fog = new Fog(HAZE, 4.5, 11);
  scene.add(new HemisphereLight(0x7a88b8, 0x3a2c20, 1.7));
  const moonLight = new DirectionalLight(0x9fb0e0, 0.7);
  moonLight.position.set(-4, 6, -3);
  scene.add(moonLight);
  for (const o of buildSky()) scene.add(o);

  const fire = buildFire();
  scene.add(fire.group);

  // The log the knight sits on.
  const seatMat = mat(0x5a3a22);
  const seat = mesh(new CylinderGeometry(0.11, 0.11, 0.62, 8), seatMat, -0.98, 0.11, 0.1);
  seat.rotation.set(0, 0.65, Math.PI / 2);
  scene.add(seat);

  const knight = buildKnight();
  knight.root.position.set(-0.95, 0, 0.12);
  knight.root.rotation.y = 0.65; // facing the fire and, half turned, the camera
  scene.add(knight.root);

  const propMats = propMaterials();
  let animate: Animate[] = [];
  let props = new Group();
  scene.add(props);

  const camera = new PerspectiveCamera(36, 16 / 9, 0.1, 60);
  camera.position.set(0.25, 1.3, 3.7);
  camera.lookAt(-0.15, 0.5, 0);

  let state: WorldState = { ...initial, props: [] };
  let target = POSES[initial.pose];
  let poseSince = 0; // seconds, on the loop's clock
  let last: number | undefined;
  let clock = 0;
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

  const pose = (t: number, dt: number) => {
    const j = knight.joints;
    const victory = state.pose === "victory";
    const since = t - poseSince;
    // The sword rises over the first ~1.5 s, then a small, proud lift until ~3 s.
    const speed = victory ? 2.4 : 3;
    const k = dt === Infinity ? 1 : 1 - Math.exp(-dt * speed);
    for (const key of Object.keys(target) as (keyof Joints)[]) j[key] += (target[key] - j[key]) * k;
    let bob = 0;
    const flourish = { ...j };
    if (victory && dt !== Infinity && since > 1.2 && since < 3.2) {
      const p = (since - 1.2) / 2;
      flourish.armR += 0.18 * Math.sin(p * Math.PI * 2) * (1 - p);
      bob = 0.02 * Math.sin(p * Math.PI);
    } else if (dt !== Infinity) {
      bob = (state.pose === "rest" ? 0.004 : 0.006) * Math.sin(t * 1.6); // breathing
    }
    knight.apply(flourish, bob);
  };

  const draw = (t: number, dt: number) => {
    if (!fit()) return;
    fire.flicker(t);
    for (const a of animate) a(t);
    pose(t, dt);
    renderer.render(scene, camera);
  };

  const frame = (now: number) => {
    const dt = last === undefined ? 0 : Math.min((now - last) / 1000, 0.1);
    last = now;
    clock += dt;
    draw(clock, dt);
  };

  const update = (next: WorldState) => {
    if (disposed) return;
    if (next.armor !== state.armor) knight.setArmor(next.armor);
    if (next.props.join("|") !== state.props.join("|")) {
      scene.remove(props);
      disposeTree(props, false);
      animate = [];
      props = buildProps(next.props, propMats, animate);
      scene.add(props);
    }
    if (next.pose !== state.pose || (next.pose === "victory" && next.event !== state.event)) {
      if (next.pose === "victory" && state.pose === "victory") {
        // A second victory in a row: lower the sword so it rises again.
        Object.assign(knight.joints, { armR: POSES.idle.armR, armRz: POSES.idle.armRz, grip: POSES.idle.grip });
      }
      target = POSES[next.pose];
      poseSince = clock;
    }
    state = { ...next, props: [...next.props] };
    if (next.still) {
      if (looping) renderer.setAnimationLoop(null);
      looping = false;
      last = undefined;
      draw(clock, Infinity); // the pose itself, no tween: one still frame
    } else if (!looping) {
      looping = true;
      last = undefined;
      renderer.setAnimationLoop(frame);
    }
  };

  knight.setArmor(initial.armor);
  Object.assign(knight.joints, target);
  update(initial);

  return {
    update,
    dispose() {
      if (disposed) return;
      disposed = true;
      renderer.setAnimationLoop(null);
      disposeTree(scene, true);
      for (const m of Object.values(propMats)) m.dispose();
      // A context that is already lost (the scene's fallback case) has no WEBGL_lose_context to call.
      const lost = renderer.getContext().isContextLost();
      renderer.dispose();
      if (!lost) renderer.forceContextLoss();
    },
  };
}

// Frees every geometry and material under root (and any texture a material holds), and the lights'
// shadow resources. Shared materials are collected in a Set, so each is disposed once.
function disposeTree(root: Object3D, materials: boolean) {
  const geometries = new Set<BufferGeometry>();
  const mats = new Set<Material>();
  root.traverse((o) => {
    if ((o as Light).isLight) (o as Light).dispose();
    const m = o as Mesh;
    if (m.geometry) geometries.add(m.geometry);
    if (m.material) for (const x of Array.isArray(m.material) ? m.material : [m.material]) mats.add(x);
  });
  for (const g of geometries) g.dispose();
  if (!materials) return;
  for (const m of mats) {
    for (const value of Object.values(m)) if (value instanceof Texture) value.dispose();
    m.dispose();
  }
}
