// The pieces the camp is built with: flat-shaded materials (shared by colour), boxes, limbs, glows and the
// noise behind every flicker. With campScene.ts, campKnight.ts and knightWorld.ts the only importers of three.
import {
  BoxGeometry, type BufferGeometry, CanvasTexture, type Material, Mesh, MeshBasicMaterial, type MeshBasicMaterialParameters,
  MeshStandardMaterial, type Object3D, ShaderChunk, SRGBColorSpace, Vector3,
} from "three";

// ---------- r149's light ----------

// The scene was designed on three r149, whose lights were PI times stronger and whose point light faded in a
// soft curve to its reach instead of by the square of the distance. Both are put back, so it looks as designed.
export const LIGHT = Math.PI;

const FALLOFF = "float distanceFalloff = 1.0 / max( pow( lightDistance, decayExponent ), 0.01 );";
export function softFalloff(chunk: string): string {
  return chunk.replace(FALLOFF, `if ( cutoffDistance > 0.0 ) return pow( saturate( 1.0 - lightDistance / cutoffDistance ), decayExponent );\n\t${FALLOFF}`);
}
ShaderChunk.lights_pars_begin = softFalloff(ShaderChunk.lights_pars_begin);

// ---------- materials ----------

// One kit per world: what it makes is freed with the scene.
export type Kit = ReturnType<typeof createKit>;

export function createKit() {
  const made = new Map<string, MeshStandardMaterial>();
  const matte = (color: number, roughness = 0.9, metalness = 0): MeshStandardMaterial => {
    const key = `${color}/${roughness}/${metalness}`;
    let material = made.get(key);
    if (!material) {
      material = new MeshStandardMaterial({ color, roughness, metalness, flatShading: true });
      made.set(key, material);
    }
    return material;
  };
  return { matte, steel: (color: number) => matte(color, 0.45, 0.6) };
}

// Glows by itself: no light falls on it.
export const unlit = (color: number, extra: MeshBasicMaterialParameters = {}) =>
  new MeshBasicMaterial({ color, toneMapped: false, ...extra });

// ---------- shapes ----------

export function place<T extends Object3D>(o: T, x: number, y: number, z: number): T {
  o.position.set(x, y, z);
  return o;
}

// Lit by the fire and throwing a shadow, unless told not to.
export function mesh<M extends Material>(geometry: BufferGeometry, material: M, shadow = true): Mesh<BufferGeometry, M> {
  const m = new Mesh(geometry, material);
  m.castShadow = m.receiveShadow = shadow;
  return m;
}

export const box = (w: number, h: number, d: number, material: Material, shadow = true) =>
  mesh(new BoxGeometry(w, h, d), material, shadow);

type Point = [number, number, number];
const UP = new Vector3(0, 1, 0);

// A square bar from a to b: limbs, poles, straps.
export function bar(a: Point, b: Point, thickness: number, material: Material) {
  const from = new Vector3(...a);
  const to = new Vector3(...b);
  const m = box(thickness, from.distanceTo(to) + thickness * 0.6, thickness, material);
  m.position.copy(from).add(to).multiplyScalar(0.5);
  m.quaternion.setFromUnitVectors(UP, to.sub(from).normalize());
  return m;
}

// A soft round glow, drawn on a small canvas.
export function glowTexture(inner: string, outer: string): CanvasTexture {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 128;
  const g = canvas.getContext("2d");
  if (g) {
    const gradient = g.createRadialGradient(64, 64, 0, 64, 64, 64);
    gradient.addColorStop(0, inner);
    gradient.addColorStop(1, outer);
    g.fillStyle = gradient;
    g.fillRect(0, 0, 128, 128);
  }
  const texture = new CanvasTexture(canvas);
  texture.colorSpace = SRGBColorSpace;
  return texture;
}

// About -1 to 1, smooth, never quite repeating; another offset is another flicker.
export const noise = (t: number, offset: number) =>
  Math.sin(t * 1.7 + offset) * 0.5 + Math.sin(t * 3.1 + offset * 2.3) * 0.3 + Math.sin(t * 5.9 + offset * 0.7) * 0.2;
