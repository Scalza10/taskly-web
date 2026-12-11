// The camp at night: sky, hills and pines, the fire with its light, embers and sparks, and what each level
// adds. Every level's things are built once; showing a level only switches them on (spec:
// docs/superpowers/specs/2026-12-11-campfire-scene-design.md).
import {
  AdditiveBlending, AmbientLight, BackSide, BufferAttribute, BufferGeometry, CircleGeometry, Color, ConeGeometry, CylinderGeometry,
  DirectionalLight, DodecahedronGeometry, Float32BufferAttribute, Fog, Group, HemisphereLight, Mesh, MeshBasicMaterial, type Object3D,
  PlaneGeometry, PointLight, Points, PointsMaterial, Scene, SphereGeometry, Sprite, SpriteMaterial, TorusGeometry, Vector3,
} from "three";
import { bar, box, glowTexture, type Kit, LIGHT, mesh, noise, place, unlit } from "./campKit";
import { type Gear, makeShield } from "./campKnight";
import type { Fire } from "./gameRules";

const FIRE_SCALE: Record<Fire, number> = { embers: 0.55, steady: 1, roaring: 1.25 };
const BURST_S = 1.4;

type Animate = (t: number) => void;

// ---------- sky and land ----------

function addSky(scene: Scene): Animate {
  const dome = new SphereGeometry(80, 32, 16);
  const stops: [number, Color][] = [
    [-0.1, new Color(0x5a3446)], [0.04, new Color(0x3f2944)], [0.14, new Color(0x241b3a)], [0.4, new Color(0x15112a)], [1, new Color(0x100d20)],
  ];
  const at = dome.attributes.position;
  const colors: number[] = [];
  for (let i = 0; i < at.count; i++) {
    const height = at.getY(i) / 80;
    let color = stops[stops.length - 1][1];
    for (let s = 0; s < stops.length - 1; s++) {
      if (height > stops[s + 1][0]) continue;
      const k = Math.max(0, (height - stops[s][0]) / (stops[s + 1][0] - stops[s][0]));
      color = stops[s][1].clone().lerp(stops[s + 1][1], k);
      break;
    }
    colors.push(color.r, color.g, color.b);
  }
  dome.setAttribute("color", new Float32BufferAttribute(colors, 3));
  scene.add(new Mesh(dome, new MeshBasicMaterial({ vertexColors: true, side: BackSide, fog: false, toneMapped: false })));

  // Stars from a fixed little generator, so every visit shows the same sky.
  let seed = 3;
  const random = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  const stars: number[] = [];
  for (let i = 0; i < 260; i++) {
    const around = random() * Math.PI * 2;
    const up = 0.12 + random() * 1.2;
    stars.push(70 * Math.cos(around) * Math.cos(up), 70 * Math.sin(up), 70 * Math.sin(around) * Math.cos(up));
  }
  const starGeometry = new BufferGeometry();
  starGeometry.setAttribute("position", new Float32BufferAttribute(stars, 3));
  const starLight = new PointsMaterial({ color: 0xf4ecdc, size: 2, sizeAttenuation: false, fog: false, transparent: true, toneMapped: false });
  scene.add(new Points(starGeometry, starLight));

  // The moon stays in the frame through the whole drift of the camera.
  const moon = place(new Mesh(new SphereGeometry(1.6, 16, 12), new MeshBasicMaterial({ color: 0xefe4cc, fog: false })), 12, 9.4, -45);
  const halo = new Sprite(new SpriteMaterial({
    map: glowTexture("rgba(239,228,204,0.45)", "rgba(239,228,204,0)"), fog: false, depthWrite: false, transparent: true,
  }));
  halo.scale.set(12, 12, 1);
  halo.position.copy(moon.position);
  scene.add(moon, halo);
  return (t) => { starLight.opacity = 0.75 + Math.sin(t * 1.3) * 0.15; };
}

const PINES: [number, number][] = [
  [-9, -6], [-11, -9], [-7, -10], [-13, -5], [-5, -13], [-15, -11], [8, -7], [10, -10], [12, -6], [6, -12], [14, -9], [3, -15],
  [-2, -16], [-17, -2], [16, -3], [-10, 3], [12, 2],
];

function addLand(scene: Scene, kit: Kit) {
  const ground = mesh(new CircleGeometry(60, 40), kit.matte(0x17131d));
  ground.rotation.x = -Math.PI / 2;
  ground.castShadow = false;
  scene.add(ground);
  const hills = [unlit(0x231c31, { fog: false }), unlit(0x1d1729, { fog: false })];
  for (let i = 0; i < 26; i++) {
    const around = (i / 26) * Math.PI * 2;
    const far = 44 + (i % 3) * 3;
    const height = 3.5 + ((i * 7) % 5) * 1.1;
    const hill = place(mesh(new ConeGeometry(10, height, 5), hills[i % 2], false), Math.cos(around) * far, height / 2 - 0.5, Math.sin(around) * far);
    hill.rotation.y = i;
    scene.add(hill);
  }
  PINES.forEach(([x, z], i) => {
    const height = 2.4 + (i % 4) * 0.6;
    const pine = place(new Group(), x, 0, z);
    pine.add(place(mesh(new ConeGeometry(0.75, height, 6), kit.matte(i % 2 ? 0x1c1727 : 0x221b2f)), 0, height / 2 + 0.3, 0));
    pine.add(place(mesh(new CylinderGeometry(0.1, 0.12, 0.5, 5), kit.matte(0x2b1a12)), 0, 0.25, 0));
    scene.add(pine);
  });
}

// ---------- the fire: flames, light, embers, and the sparks of a victory ----------

const FIRELIGHT = 4.2 * LIGHT;

const EMBERS = 40;
const SPARKS = 36;

function addFire(scene: Scene, kit: Kit) {
  for (let i = 0; i < 11; i++) {
    const around = (i / 11) * Math.PI * 2;
    const stone = place(mesh(new DodecahedronGeometry(0.17, 0), kit.matte(i % 2 ? 0x7a5646 : 0x6a4a3c)), Math.cos(around) * 0.78, 0.08, Math.sin(around) * 0.78);
    stone.scale.set(1.1, 0.65, 0.9);
    stone.rotation.set(i, i * 2, 0);
    scene.add(stone);
  }
  [0.5, -0.6].forEach((turn, i) => {
    const wood = place(mesh(new CylinderGeometry(0.08, 0.09, 1.1, 6), kit.matte(i ? 0x4a2c1e : 0x3b2418)), 0, 0.12, 0);
    wood.rotation.set(Math.PI / 2, turn * 1.6, (Math.PI / 2.4) * (i ? -1 : 1));
    scene.add(wood);
  });
  const coals = place(new Mesh(new CircleGeometry(0.45, 8), unlit(0xff6a20)), 0, 0.04, 0);
  coals.rotation.x = -Math.PI / 2;
  scene.add(coals);

  const fire = new Group();
  scene.add(fire);
  // Drawn in this order, the bright heart last: three would sort them by their middles and hide it.
  const flames = ([
    [0.36, 1.25, 0xe8502a, 0, 0, 7.1, 0],
    [0.26, 1.0, 0xff9436, 0.03, 0.02, 9.3, 1.7],
    [0.14, 0.66, 0xfff0b0, 0.02, 0.04, 11.7, 3.1],
    [0.15, 0.55, 0xf06a2a, -0.3, 0.12, 8.2, 4.4],
    [0.13, 0.48, 0xff9a3c, 0.28, -0.14, 10.1, 5.9],
  ] as const).map(([radius, height, color, x, z, speed, offset], i) => {
    const cone = new ConeGeometry(radius, height, 5, 1).translate(0, height / 2, 0);
    const flame = place(new Mesh(cone, unlit(color, { transparent: true, opacity: 0.92, depthWrite: false })), x, 0.08, z);
    flame.renderOrder = i + 1;
    fire.add(flame);
    return { flame, speed, offset };
  });

  const light = place(new PointLight(0xff8a3d, FIRELIGHT, 24, 1.7), 0, 0.9, 0);
  light.castShadow = true;
  light.shadow.mapSize.set(1024, 1024);
  light.shadow.bias = -0.004;
  light.shadow.radius = 4;
  scene.add(light);

  const pool = new MeshBasicMaterial({
    map: glowTexture("rgba(255,150,70,0.75)", "rgba(255,120,46,0)"), transparent: true, depthWrite: false, blending: AdditiveBlending,
    fog: false, toneMapped: false,
  });
  const glow = place(new Mesh(new PlaneGeometry(1, 1), pool), 0, 0.02, 0);
  glow.rotation.x = -Math.PI / 2;
  scene.add(glow);

  const dots = (count: number, color: number, size: number, order: number) => {
    const at = new BufferAttribute(new Float32Array(count * 3), 3);
    const points = new Points(new BufferGeometry().setAttribute("position", at), new PointsMaterial({
      color, size, transparent: true, depthWrite: false, blending: AdditiveBlending, toneMapped: false,
    }));
    points.renderOrder = order;
    points.frustumCulled = false; // they move, and their bounds were taken before they did
    scene.add(points);
    return { at, points };
  };
  const embers = dots(EMBERS, 0xffc070, 0.07, 7);
  const ember = Array.from({ length: EMBERS }, () => ({ age: Math.random() * 3, life: 2.2 + Math.random() * 2, x: 0, z: 0, dx: 0, dz: 0 }));
  const sparks = dots(SPARKS, 0xffd76a, 0.1, 8);
  const spark = Array.from({ length: SPARKS }, () => {
    const around = Math.random() * Math.PI * 2, up = 0.3 + Math.random(), speed = 2 + Math.random() * 2.5;
    const flight = new Vector3(Math.cos(around) * Math.cos(up) * speed, Math.sin(up) * speed + 1.5, Math.sin(around) * Math.cos(up) * speed);
    return { flight, offset: Math.random() * BURST_S };
  });
  const ringGlow = unlit(0xe0a040, { transparent: true, depthWrite: false, blending: AdditiveBlending });
  const ring = place(new Mesh(new TorusGeometry(1, 0.03, 6, 40), ringGlow), 0, 0.3, 0);
  ring.rotation.x = -Math.PI / 2;
  scene.add(ring);

  // size: the fire's own; boost: a celebration's. won: how long the victory has lasted, if there is one.
  return (t: number, dt: number, size: Fire, boost: number, won: number | undefined) => {
    const scale = FIRE_SCALE[size] * boost;
    fire.scale.setScalar(scale);
    for (const { flame, speed, offset } of flames) {
      flame.scale.y = 1 + noise(t * speed * 0.35, offset) * 0.16;
      flame.scale.x = flame.scale.z = 1 + noise(t * speed * 0.3, offset + 9) * 0.06;
      flame.rotation.z = noise(t * speed * 0.25, offset + 3) * 0.08;
      flame.rotation.y = t * 0.6 + offset;
    }
    const flicker = noise(t * 3, 0) * 0.12;
    light.intensity = FIRELIGHT * (1 + flicker) * (0.65 + scale * 0.35) * (won === undefined ? 1 : 1.25);
    light.position.x = noise(t * 2, 5) * 0.05;
    const reach = 7.5 * (0.75 + scale * 0.25) * (1 + flicker * 0.5);
    glow.scale.set(reach, reach * 0.85, 1);
    pool.opacity = 0.7 + flicker;

    ember.forEach((e, i) => {
      e.age += dt * (won === undefined ? 1 : 1.6);
      if (e.age > e.life) {
        e.age = 0;
        e.life = 2.2 + Math.random() * 2;
        e.x = (Math.random() - 0.5) * 0.4;
        e.z = (Math.random() - 0.5) * 0.4;
        e.dx = (Math.random() - 0.5) * 0.5;
        e.dz = (Math.random() - 0.5) * 0.5;
      }
      const k = e.age / e.life;
      embers.at.setXYZ(i, e.x + e.dx * k + Math.sin(e.age * 3 + i) * 0.05, 0.4 + k * 2.6 * Math.max(0.7, scale), e.z + e.dz * k);
    });
    embers.at.needsUpdate = true;

    sparks.points.visible = ring.visible = won !== undefined;
    if (won === undefined) return;
    spark.forEach(({ flight, offset }, i) => {
      const k = (won + offset) % BURST_S;
      sparks.at.setXYZ(i, flight.x * k, 0.8 + flight.y * k - 2.2 * k * k, flight.z * k);
    });
    sparks.at.needsUpdate = true;
    const k = (won % BURST_S) / BURST_S;
    ring.scale.setScalar(0.4 + k * 3.5);
    ringGlow.opacity = (1 - k) * 0.55;
  };
}

// ---------- the camp: level 1's things, then one step every 5 levels ----------

function addCamp(scene: Scene, kit: Kit, gear: Gear): { animate: Animate[]; laidDown: Object3D[] } {
  const { matte, steel } = kit;
  const animate: Animate[] = [];
  const wood = matte(0x3b2418), gold = steel(0xc9a24a);

  // He sits on a stump. Keep his round shield away from the seat: against it, it made a wheelchair.
  const seat = place(new Group(), -1.56, 0, 0.05), bark = matte(0x3e2619);
  seat.add(place(mesh(new CylinderGeometry(0.33, 0.4, 0.4, 8), bark), 0, 0.2, 0));
  seat.add(place(mesh(new CylinderGeometry(0.3, 0.3, 0.03, 8), matte(0x8a6238)), 0, 0.405, 0));
  for (const [far, around] of [[0.36, 0.5], [0.4, 2.2], [0.38, 3.9], [0.36, 5.2]]) {
    const root = place(box(0.34, 0.14, 0.15, bark), Math.cos(around) * far, 0.06, Math.sin(around) * far);
    root.rotation.set(0, -around, -0.25);
    seat.add(root);
  }
  const bedroll = place(mesh(new CylinderGeometry(0.17, 0.17, 0.95, 8), matte(0x4f5c3f)), -2.5, 0.17, 1.0);
  bedroll.rotation.set(0, 0.5, Math.PI / 2);
  const sack = place(mesh(new DodecahedronGeometry(0.24, 0), matte(0x7a6248)), 1.9, 0.26, 1.0);
  sack.scale.set(1, 1.2, 0.9);
  scene.add(seat, bedroll, sack, place(box(0.12, 0.08, 0.12, matte(0x2b1a12)), 1.9, 0.56, 1.0));

  const sword = place(new Group(), -2.3, -0.05, 0.45);
  sword.add(place(box(0.07, 0.95, 0.025, steel(0xa8b6ca)), 0, 0.42, 0), place(box(0.34, 0.06, 0.07, matte(0x6b4a2a)), 0, 0.92, 0));
  sword.add(place(box(0.06, 0.22, 0.06, wood), 0, 1.06, 0), place(mesh(new SphereGeometry(0.05, 6, 4), gold), 0, 1.19, 0));
  sword.rotation.set(0.12, 0.6, -0.12);
  const shield = place(makeShield(kit), -2.33, 0.45, 0.68); // leaning on the sword
  shield.rotation.set(-0.22, 0.15, 0);
  scene.add(sword, shield);

  // 5: a tent
  const tent = place(new Group(), -3.3, 0, -1.7);
  const canvas = place(mesh(new ConeGeometry(1.25, 1.55, 4), matte(0x5e4c38)), 0, 0.775, 0);
  canvas.rotation.y = Math.PI / 4;
  const door = place(mesh(new ConeGeometry(0.36, 0.95, 3), matte(0x120e0c)), 0.62, 0.47, 0);
  door.rotation.y = Math.PI;
  tent.add(canvas, door);
  tent.rotation.y = 0.35;
  scene.add(gear(tent, 5));

  // 10: a pot over the fire (and his helm and plate, in campKnight)
  const spit = new Group();
  spit.add(bar([-0.75, 0, 0], [-0.72, 1.5, 0], 0.06, wood), bar([0.75, 0, 0], [0.72, 1.5, 0], 0.06, wood));
  spit.add(bar([-0.8, 1.45, 0], [0.8, 1.45, 0], 0.05, matte(0x4a2c1e)), bar([0, 1.45, 0], [0, 1.3, 0], 0.02, matte(0x1a1410)));
  spit.add(place(mesh(new CylinderGeometry(0.2, 0.15, 0.24, 8), steel(0x3a3a44)), 0, 1.18, 0));
  spit.rotation.y = 0.15;
  scene.add(gear(spit, 10));

  // 15: his banner
  const banner = place(new Group(), 2.7, 0, -1.3);
  const flag = place(new Group(), 0.03, 2.15, 0);
  const sun = place(mesh(new CylinderGeometry(0.11, 0.11, 0.04, 10), matte(0xe0b458, 0.5, 0.5)), 0.45, 0, 0.02);
  sun.rotation.x = Math.PI / 2;
  flag.add(place(box(0.85, 0.55, 0.03, matte(0x9c2f28)), 0.45, 0, 0), sun);
  banner.add(bar([0, 0, 0], [0, 2.5, 0], 0.07, matte(0x4a3020)), flag);
  banner.rotation.y = -0.5;
  scene.add(gear(banner, 15));
  animate.push((t) => { flag.rotation.y = Math.sin(t * 2.2) * 0.25; });

  // 20: a treasure chest (and his cape)
  const chest = place(new Group(), 2.0, 0, -0.5);
  chest.add(place(box(0.75, 0.4, 0.5, matte(0x5a3420)), 0, 0.2, 0), place(box(0.77, 0.14, 0.52, matte(0x7a4a2c)), 0, 0.47, 0));
  for (const x of [-0.2, 0.2]) chest.add(place(box(0.06, 0.56, 0.54, gold), x, 0.28, 0));
  const gleam = place(new Mesh(new PlaneGeometry(0.6, 0.35), new MeshBasicMaterial({
    color: 0xffd77a, transparent: true, opacity: 0.6, blending: AdditiveBlending, depthWrite: false,
  })), 0, 0.56, 0);
  gleam.rotation.x = -Math.PI / 2;
  chest.add(gleam);
  chest.rotation.y = -0.6;
  scene.add(gear(chest, 20));

  // 25: a horse behind the tent, looking at the fire
  const coat = matte(0x6e4a2f), mane = matte(0x2a1a12);
  const horse = place(new Group(), -5.6, 0, -3.0);
  horse.add(place(box(1.25, 0.52, 0.46, coat), 0, 1.12, 0));
  for (const [x, z] of [[0.48, 0.14], [0.48, -0.14], [-0.48, 0.14], [-0.48, -0.14]]) {
    horse.add(place(box(0.15, 0.9, 0.15, coat), x, 0.45, z), place(box(0.18, 0.12, 0.18, mane), x, 0.06, z));
  }
  horse.add(place(box(0.5, 0.08, 0.52, matte(0x8e1f22)), -0.05, 1.41, 0), place(box(0.34, 0.12, 0.34, matte(0x4a2c1e)), -0.05, 1.5, 0));
  const neck = place(new Group(), 0.52, 1.25, 0);
  neck.add(place(box(0.28, 0.72, 0.26, coat), 0, 0.3, 0), place(box(0.1, 0.74, 0.1, mane), -0.17, 0.36, 0));
  neck.add(place(box(0.56, 0.26, 0.24, coat), 0.2, 0.68, 0), place(box(0.16, 0.2, 0.22, mane), 0.46, 0.66, 0));
  for (const z of [0.08, -0.08]) neck.add(place(box(0.07, 0.15, 0.06, coat), -0.02, 0.87, z));
  const tail = place(new Group(), -0.63, 1.3, 0);
  tail.add(place(box(0.12, 0.7, 0.12, mane), -0.06, -0.32, 0));
  horse.add(neck, tail);
  horse.rotation.y = -0.12;
  scene.add(gear(horse, 25));
  animate.push((t) => {
    neck.rotation.z = -0.5 - Math.max(0, Math.sin(t * 0.45)) * 0.22;
    tail.rotation.set(Math.sin(t * 2.3) * 0.12, 0, -0.15 + Math.sin(t * 1.6) * 0.16);
  });

  // 30: an oath stone with glowing runes
  const oath = place(new Group(), 1.15, 0, -3.6);
  const slab = place(mesh(new CylinderGeometry(0.34, 0.52, 2.5, 5), matte(0x6a6672)), 0, 1.2, 0);
  slab.scale.z = 0.6;
  oath.add(slab);
  [[-0.55, 0.2], [0.6, 0.1], [0.3, 0.45]].forEach(([x, z], i) => {
    oath.add(place(mesh(new DodecahedronGeometry(0.2 - i * 0.03, 0), matte(0x55525c)), x, 0.1, z));
  });
  const rune = unlit(0xffb45a, { transparent: true });
  for (const [x, y, turn] of [[0, 1.95, 0.2], [0.06, 1.6, -0.5], [-0.05, 1.3, 0.5], [0.02, 0.98, -0.15]]) {
    const stem = place(box(0.05, 0.22, 0.03, rune, false), x, y, 0.31);
    const branch = place(box(0.04, 0.14, 0.03, rune, false), x + 0.06, y + 0.02, 0.31);
    stem.rotation.z = turn;
    branch.rotation.z = turn + 0.9;
    oath.add(stem, branch);
  }
  oath.rotation.set(0, 0.12, 0.05);
  scene.add(gear(oath, 30));
  animate.push((t) => { rune.opacity = 0.62 + Math.sin(t * 0.9) * 0.28; });

  // 35: a war drum (and his armour turns golden)
  const drum = place(new Group(), 3.0, 0, 0.35);
  const hide = matte(0xd8c39a);
  drum.add(place(mesh(new CylinderGeometry(0.42, 0.36, 0.6, 10), matte(0x8e1f22)), 0, 0.36, 0));
  drum.add(place(mesh(new CylinderGeometry(0.44, 0.44, 0.06, 10), hide), 0, 0.69, 0));
  for (const [radius, y] of [[0.43, 0.62], [0.37, 0.1]]) {
    const hoop = place(mesh(new TorusGeometry(radius, 0.03, 4, 10), gold), 0, y, 0);
    hoop.rotation.x = Math.PI / 2;
    drum.add(hoop);
  }
  for (let i = 0; i < 8; i++) {
    const around = (i / 8) * Math.PI * 2;
    const rope = place(box(0.02, 0.5, 0.02, hide), Math.cos(around) * 0.405, 0.36, Math.sin(around) * 0.405);
    rope.rotation.set(0, -around, -0.1);
    drum.add(rope);
  }
  for (const [x, slant] of [[-0.12, 0.175], [0.12, -0.15]]) drum.add(bar([x, 0.75, -0.25], [x + slant, 0.77, 0.3], 0.04, matte(0x6b4a2a)));
  scene.add(gear(drum, 35));

  // 40: a forge and its anvil
  const forge = place(new Group(), -1.75, 0, -3.3);
  const hot = unlit(0xff7a2a);
  forge.add(place(box(1.15, 0.7, 0.75, matte(0x5a5058)), 0, 0.35, 0), place(box(1.25, 0.1, 0.85, matte(0x443c46)), 0, 0.72, 0));
  forge.add(place(box(0.5, 1.5, 0.4, matte(0x38323c)), -0.2, 1.45, -0.25));
  forge.add(place(box(0.5, 0.3, 0.03, hot, false), 0.05, 0.36, 0.38), place(box(0.5, 0.05, 0.4, hot, false), 0.28, 0.79, 0.08));
  const anvil = place(new Group(), 1.0, 0, 0.4);
  anvil.add(place(mesh(new CylinderGeometry(0.2, 0.22, 0.4, 7), matte(0x3e2619)), 0, 0.2, 0));
  anvil.add(place(box(0.2, 0.14, 0.18, steel(0x4c4c58)), 0, 0.47, 0), place(box(0.54, 0.12, 0.22, steel(0x6a6a78)), 0.04, 0.59, 0));
  forge.add(anvil);
  forge.rotation.y = 0.2;
  scene.add(gear(forge, 40));
  animate.push((t) => { hot.color.setRGB(1, 0.2 + noise(t * 2.2, 2) * 0.06, 0.025); });

  // 45: his keep on the hill, its beacon lit
  const keep = place(new Group(), -17.5, 0, -27);
  const wall = unlit(0x2e2638, { fog: false }), stone = unlit(0x241d2f, { fog: false }), lit = unlit(0xffb45a, { fog: false });
  keep.add(place(mesh(new CylinderGeometry(1.25, 1.5, 6.4, 8), wall, false), 0, 3.2, 0));
  keep.add(place(mesh(new CylinderGeometry(1.55, 1.3, 0.6, 8), stone, false), 0, 6.5, 0));
  for (let i = 0; i < 8; i++) {
    const around = (i / 8) * Math.PI * 2 + 0.39;
    keep.add(place(box(0.5, 0.55, 0.5, stone, false), Math.cos(around) * 1.35, 7.0, Math.sin(around) * 1.35));
  }
  keep.add(place(box(5.2, 2.4, 0.7, stone, false), 2.6, 1.2, 0));
  for (let i = 0; i < 5; i++) keep.add(place(box(0.55, 0.5, 0.7, stone, false), 1.5 + i * 0.95, 2.6, 0));
  for (const [x, y] of [[0.1, 4.9], [-0.35, 3.1]]) keep.add(place(box(0.28, 0.6, 0.1, lit, false), x, y, 1.42));
  const beacon = place(mesh(new ConeGeometry(0.4, 1.1, 5), unlit(0xff9436, { fog: false }), false), 0, 7.5, 0);
  keep.add(beacon);
  keep.scale.setScalar(0.82);
  scene.add(gear(keep, 45));
  animate.push((t) => {
    beacon.scale.y = 1 + noise(t * 2.6, 4) * 0.2;
    beacon.rotation.y = t * 0.6;
  });

  // 50: the dragon's skull
  const bone = matte(0xd8cbb0), oldBone = matte(0xb8a88a), socket = matte(0x1a1210);
  const ember = unlit(0xff7a2a);
  const skull = place(new Group(), -3.45, 0, 1.2);
  skull.add(place(box(0.72, 0.5, 0.7, bone), 0, 0.5, 0), place(box(0.8, 0.28, 0.46, bone), 0.68, 0.42, 0));
  skull.add(place(box(0.16, 0.14, 0.36, oldBone), 1.0, 0.6, 0), place(box(1.15, 0.1, 0.5, oldBone), 0.45, 0.07, 0));
  for (const z of [0.2, -0.2]) {
    skull.add(place(box(0.24, 0.2, 0.06, socket), 0.16, 0.56, z * 1.72), place(box(0.3, 0.1, 0.16, oldBone), 0.18, 0.74, z * 1.45));
    for (let i = 0; i < 4; i++) {
      const tooth = place(mesh(new ConeGeometry(0.05, 0.2, 4), bone), 0.45 + i * 0.18, 0.2, z);
      tooth.rotation.z = Math.PI;
      skull.add(tooth);
    }
    skull.add(bar([-0.25, 0.66, z], [-0.75, 0.98, z * 2], 0.15, oldBone), bar([-0.75, 0.98, z * 2], [-1.0, 1.4, z * 2.1], 0.09, bone));
    skull.add(place(box(0.08, 0.08, 0.03, ember, false), 0.18, 0.56, z * 1.872));
  }
  skull.rotation.y = -0.2;
  skull.scale.setScalar(0.78);
  scene.add(gear(skull, 50));
  animate.push((t) => { ember.color.setRGB(1, 0.2 + Math.sin(t * 1.1) * 0.08, 0.03); });

  return { animate, laidDown: [sword, shield] };
}

// ---------- all of it ----------

export function buildCamp(kit: Kit, gear: Gear) {
  const scene = new Scene();
  scene.fog = new Fog(0x2a1f36, 16, 60);
  const twinkle = addSky(scene);
  addLand(scene, kit);
  scene.add(new HemisphereLight(0x7a6aaa, 0x4a2a1e, 0.6 * LIGHT), new AmbientLight(0x3a3460, 0.3 * LIGHT));
  scene.add(place(new DirectionalLight(0x8a90c8, 0.22 * LIGHT), 10, 14, -12)); // the moon's
  // Warm light from the viewer's side: the moon is behind the camp, so what the fire missed was black.
  scene.add(place(new DirectionalLight(0xffb486, 0.65 * LIGHT), 2, 4, 12));
  const burn = addFire(scene, kit);
  const { animate, laidDown } = addCamp(scene, kit, gear);
  return {
    scene,
    laidDown, // his sword and shield, while he isn't holding them
    burn,
    animate(t: number) {
      twinkle(t);
      for (const a of animate) a(t);
    },
  };
}
