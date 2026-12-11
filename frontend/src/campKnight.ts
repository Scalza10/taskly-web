// The knight in three poses: seated with his hands to the fire, seated with a fist up (the day is done), and
// standing with sword and shield (a boss fell). Two bodies, seated and standing, one shown at a time; arms swap
// the same way. `gear` names what a level brings, for the scene to show.
import { AdditiveBlending, ConeGeometry, CylinderGeometry, Group, type Object3D, SphereGeometry, Sprite, SpriteMaterial, TorusGeometry } from "three";
import { bar, box, glowTexture, type Kit, mesh, place } from "./campKit";

export type Pose = "rest" | "cheer" | "stand" | "victory";
export type Gear = (o: Object3D, from: number, to?: number) => Object3D; // shown from a level (to another)

const PLATE = { color: 0x8a93a0, metalness: 0.6 };
const GOLDEN = { color: 0xe0aa3c, metalness: 0.35 };
export const GOLDEN_LEVEL = 35;

export function makeShield(kit: Kit): Group {
  const shield = new Group();
  const face = mesh(new CylinderGeometry(0.34, 0.34, 0.05, 10), kit.matte(0x6a2c1a));
  face.rotation.x = Math.PI / 2;
  shield.add(face, mesh(new TorusGeometry(0.34, 0.035, 4, 10), kit.matte(0x3e1a10)));
  shield.add(place(mesh(new SphereGeometry(0.08, 8, 6), kit.steel(0xc9a24a)), 0, 0, 0.04));
  return shield;
}

export function buildKnight(kit: Kit, gear: Gear) {
  const tunic = kit.matte(0x7a3624), skin = kit.matte(0xc98b62), hair = kit.matte(0x2e1c14), eye = kit.matte(0x1a100c);
  const trousers = kit.matte(0x3d2c24), boot = kit.matte(0x24180f), belt = kit.matte(0x2b1a12), grip = kit.matte(0x6b4a2a);
  const armour = kit.steel(PLATE.color), cape = kit.matte(0x8e1f22), gold = kit.steel(0xc9a24a), blade = kit.steel(0xa8b6ca);

  const addHead = (parent: Group, y: number): Group => {
    const head = new Group();
    head.position.y = y;
    head.add(place(box(0.34, 0.34, 0.34, skin), 0, 0.17, 0));
    for (const z of [0.08, -0.08]) head.add(place(box(0.05, 0.05, 0.05, eye), 0.17, 0.2, z));
    head.add(gear(place(box(0.37, 0.12, 0.37, hair), -0.01, 0.35, 0), 1, 9));
    head.add(gear(place(box(0.08, 0.16, 0.36, hair), -0.15, 0.24, 0), 1, 9));
    const helm = new Group();
    const top = place(mesh(new ConeGeometry(0.25, 0.16, 4), armour), 0, 0.5, 0);
    top.rotation.y = Math.PI / 4;
    helm.add(place(box(0.39, 0.2, 0.39, armour), 0, 0.33, 0), top, place(box(0.04, 0.18, 0.05, armour), 0.19, 0.2, 0));
    head.add(gear(helm, 10));
    const plume = new Group();
    plume.add(place(box(0.3, 0.2, 0.08, cape), -0.02, 0.66, 0), place(box(0.1, 0.32, 0.08, cape), -0.2, 0.52, 0));
    head.add(gear(plume, GOLDEN_LEVEL));
    parent.add(head);
    return head;
  };
  const addTorso = (parent: Group, height: number, beltY: number) => {
    parent.add(place(box(0.38, height, 0.5, tunic), 0, height / 2, 0));
    parent.add(place(box(0.4, 0.07, 0.52, belt), 0, beltY, 0), place(box(0.05, 0.08, 0.08, gold), 0.2, beltY, 0));
    parent.add(gear(place(box(0.42, height * 0.55, 0.52, armour), 0, height * 0.68, 0), 10));
    for (const z of [0.29, -0.29]) parent.add(gear(place(mesh(new SphereGeometry(0.13, 6, 4), armour), 0, height * 0.95, z), 10));
    parent.add(gear(place(box(0.05, height * 1.35, 0.5, cape), -0.22, height * 0.35, 0), 20));
  };
  // Shoulder, elbow, wrist, and the hand at the end.
  const arm = (parent: Group, a: [number, number, number], b: [number, number, number], c: [number, number, number],
    hand: [number, number, number], size: number) => {
    parent.add(bar(a, b, 0.13, tunic), bar(b, c, 0.12, tunic), place(box(size, size, size, skin), ...hand));
  };

  // ---- seated ----
  const seated = place(new Group(), -1.5, 0, 0.05);
  seated.rotation.y = -0.25;
  const lean = new Group();
  lean.position.y = 0.44;
  lean.rotation.z = -0.14;
  const chest = new Group(); // breathes
  seated.add(lean);
  lean.add(chest);
  addTorso(chest, 0.6, 0.08);
  const head = addHead(chest, 0.62);
  for (const z of [0.13, -0.13]) {
    seated.add(bar([0, 0.42, z], [0.5, 0.42, z], 0.17, trousers), bar([0.5, 0.42, z], [0.55, 0.05, z], 0.16, trousers));
    seated.add(place(box(0.26, 0.1, 0.17, boot), 0.6, 0.05, z));
  }
  const toFire = new Group();
  for (const z of [0.31, -0.31]) arm(toFire, [0, 0.52, z], [0.22, 0.25, z * 0.9], [0.55, 0.34, z * 0.6], [0.6, 0.36, z * 0.55], 0.11);
  const cheer = new Group();
  arm(cheer, [0, 0.52, -0.31], [0.22, 0.25, -0.28], [0.55, 0.34, -0.19], [0.6, 0.36, -0.17], 0.11);
  const fist = place(new Group(), 0, 0.52, 0.31); // turns at the shoulder
  arm(fist, [0, 0, 0], [0.24, 0.26, 0.14], [0.42, 0.62, 0.18], [0.45, 0.7, 0.18], 0.15);
  cheer.add(fist);
  chest.add(toFire, cheer);

  // ---- standing ----
  const standing = place(new Group(), -1.0, 0, 0.35);
  standing.rotation.y = -0.75;
  const body = new Group(); // rises as he gets up
  standing.add(body);
  for (const z of [0.12, -0.12]) body.add(place(box(0.17, 0.82, 0.17, trousers), 0, 0.46, z), place(box(0.26, 0.1, 0.18, boot), 0.04, 0.05, z));
  const trunk = new Group();
  trunk.position.y = 0.86;
  body.add(trunk);
  addTorso(trunk, 0.62, 0.06);
  addHead(trunk, 0.64);
  trunk.add(bar([0, 0.54, -0.31], [0.12, 0.3, -0.38], 0.13, tunic), bar([0.12, 0.3, -0.38], [0.3, 0.2, -0.34], 0.12, tunic));
  const held = place(makeShield(kit), 0.36, 0.26, -0.4);
  held.rotation.y = Math.PI / 2 - 0.5;
  trunk.add(held);
  const lowered = new Group();
  arm(lowered, [0, 0.54, 0.31], [0.08, 0.22, 0.36], [0.16, -0.06, 0.36], [0.17, -0.12, 0.36], 0.12);
  const low = place(box(0.07, 0.9, 0.025, blade), 0.24, -0.6, 0.36);
  low.rotation.z = 0.12;
  lowered.add(low, place(box(0.07, 0.06, 0.3, grip), 0.2, -0.18, 0.36));
  const raised = place(new Group(), 0, 0.54, 0.31); // turns at the shoulder
  arm(raised, [0, 0, 0], [0.12, 0.32, 0.03], [0.14, 0.66, 0.02], [0.14, 0.72, 0.02], 0.13);
  raised.add(place(box(0.3, 0.06, 0.07, grip), 0.14, 0.8, 0.02), place(box(0.07, 1.0, 0.025, blade), 0.15, 1.32, 0.02));
  const glint = new SpriteMaterial({
    map: glowTexture("rgba(255,243,196,1)", "rgba(255,243,196,0)"), transparent: true, depthWrite: false, blending: AdditiveBlending,
  });
  const star = place(new Sprite(glint), 0.15, 1.84, 0.02);
  star.scale.set(0.35, 0.35, 1);
  raised.add(star);
  trunk.add(lowered, raised);

  return {
    parts: [seated, standing],
    setLevel(level: number) {
      const metal = level >= GOLDEN_LEVEL ? GOLDEN : PLATE;
      armour.color.setHex(metal.color);
      armour.metalness = metal.metalness;
    },
    setPose(pose: Pose) {
      seated.visible = pose === "rest" || pose === "cheer";
      standing.visible = !seated.visible;
      toFire.visible = pose === "rest";
      cheer.visible = pose === "cheer";
      lowered.visible = pose === "stand";
      raised.visible = pose === "victory";
    },
    // t is the world's clock; since, the seconds in this pose.
    animate(pose: Pose, t: number, since: number) {
      chest.scale.y = 1 + Math.sin((t * Math.PI * 2) / 4) * 0.015;
      head.rotation.y = Math.sin(t * 0.35) > 0.93 ? -0.35 : 0;
      if (pose === "cheer") fist.rotation.z = 0.05 + Math.sin(since * 10) * 0.14;
      body.position.y = pose === "stand" ? Math.min(0, -0.2 + since * 0.8) : 0;
      standing.position.y = 0;
      if (pose === "victory") {
        const beat = (since % 0.9) / 0.9;
        standing.position.y = beat < 0.55 ? Math.sin((beat / 0.55) * Math.PI) * 0.16 : 0;
        raised.rotation.z = Math.sin((since * Math.PI * 2) / 0.9) * 0.12;
        glint.opacity = 0.6 + Math.sin(since * 8) * 0.4;
      }
    },
  };
}
