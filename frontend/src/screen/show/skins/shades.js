// From aivis-one/DJMUXES@822ef83: show/skins/shades.js
// What the party looks share: a fly's material in another finish, and its sunglasses.
import * as THREE from "three";

// a copy of one of the fly's materials with other values; what the material has not is left out
export function finish(base, values) {
  const material = base.clone();
  material.setValues(Object.fromEntries(Object.entries(values).filter(([key]) => material[key] !== undefined)));
  return material;
}

const oval = (s, x, y, z, rx, ry, turn) => Array.from({ length: 24 }, (_, i) => {
  const a = (i / 24) * Math.PI * 2;
  return new THREE.Vector3(s * x + Math.cos(a) * rx * Math.cos(turn), y + Math.sin(a) * ry, z + Math.cos(a) * rx * Math.sin(turn));
});

// Glasses in a head's own space, front +z. frame(points, thickness, closed, segments) draws one piece.
export function glasses(lens, frame) {
  const x = 0.33, y = 0.08, z = 0.68, r = 0.3;
  const g = new THREE.Group();
  const at = (px, py, pz) => new THREE.Vector3(px, py, pz);
  for (const s of [-1, 1]) {
    const disc = new THREE.Mesh(new THREE.CircleGeometry(r, 32), lens);
    disc.position.set(s * x, y, z);
    disc.scale.y = 0.82;
    disc.rotation.y = s * 0.35;
    g.add(disc);
    g.add(frame(oval(s, x, y, z + 0.004, r, r * 0.82, -s * 0.35), r * 0.09, true, 64));
    g.add(frame([at(s * (x + r * 0.92), y + r * 0.2, z - r * 0.33), at(s * (x + r * 1.25), y + r * 0.25, z - r * 1.6)], r * 0.07, false, 4));
  }
  g.add(frame([at(-(x - r * 0.95), y + r * 0.25, z + r * 0.3), at(0, y + r * 0.45, z + r * 0.4), at(x - r * 0.95, y + r * 0.25, z + r * 0.3)], r * 0.07, false, 16));
  return g;
}

export const tube = (points, radius, closed, segments, material, sides = 8) =>
  new THREE.Mesh(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(points, closed, "centripetal"), segments, radius, sides, closed), material);
