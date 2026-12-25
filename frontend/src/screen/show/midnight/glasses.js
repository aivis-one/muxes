// From aivis-one/DJMUXES@822ef83: show/midnight/glasses.js
// Two champagne glasses and the spark of their clink, simple shapes made in code.
import * as THREE from "three";
import { mesh } from "../fly/fly.js";

export const BOWL = 0.42;   // the middle of the bowl above the grip
export const RADIUS = 0.13; // of the bowl

const lathe = (points) => new THREE.LatheGeometry(points.map(([r, y]) => new THREE.Vector2(r, y)), 24);

// origin where the hand grips the stem, +y up
export function createGlass() {
  const crystal = new THREE.MeshStandardMaterial({
    color: 0xe8f4ff, roughness: 0.08, metalness: 0.3, transparent: true, opacity: 0.4, depthWrite: false, side: THREE.DoubleSide,
  });
  const edge = new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 0.15, metalness: 0.5, emissive: 0x6a7080 });
  const wine = new THREE.MeshStandardMaterial({ color: 0xffc83d, roughness: 0.2, emissive: 0x9a6400 });
  const glass = new THREE.Group();
  const bowl = lathe([[0.02, 0.2], [0.09, 0.27], [RADIUS, 0.4], [RADIUS * 0.95, 0.52], [0.105, 0.64]]);
  const drink = lathe([[0.001, 0.22], [0.08, 0.28], [RADIUS - 0.015, 0.4], [0.105, 0.52], [0.001, 0.52]]);
  const rim = mesh(new THREE.TorusGeometry(0.105, 0.011, 8, 28), edge, [0, 0.64, 0]);
  rim.rotation.x = Math.PI / 2;
  glass.add(
    mesh(drink, wine), mesh(bowl, crystal), rim,
    mesh(new THREE.CylinderGeometry(0.02, 0.02, 0.38, 8), edge, [0, 0.02, 0]),
    mesh(new THREE.CylinderGeometry(0.09, 0.1, 0.025, 24), edge, [0, -0.18, 0]),
  );
  glass.traverse((o) => (o.castShadow = false));
  return glass;
}

// a small star of rays, drawn over everything where the rims meet
export function createSpark() {
  const light = new THREE.MeshBasicMaterial({ color: 0xfff3b0, transparent: true, depthTest: false, toneMapped: false });
  const ray = new THREE.BoxGeometry(0.34, 0.06, 0.06);
  const spark = new THREE.Group();
  for (let i = 0; i < 8; i++) {
    const a = (i * Math.PI) / 4;
    const reach = i % 2 ? 0.36 : 0.46;
    const m = mesh(ray, light, [Math.cos(a) * reach, Math.sin(a) * reach, 0]);
    m.rotation.z = a;
    m.renderOrder = 10;
    m.castShadow = false;
    spark.add(m);
  }
  spark.visible = false;
  return spark;
}

export function free(object) {
  object.removeFromParent();
  object.traverse((o) => {
    o.geometry?.dispose();
    o.material?.dispose();
  });
}
