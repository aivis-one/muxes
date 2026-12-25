// From aivis-one/DJMUXES@822ef83: show/skins/golden-hall.js
// The golden hall's own things: a mirror ball with its spots going round the walls, warm side curtains.
// The spots only move; their brightness stays, so nothing flashes.
import * as THREE from "three";
import { canvasTex, mesh } from "../fly/fly.js";

const SPOTS = 110;
const BALL = new THREE.Vector3(0.4, 4.75, -3.6);
const WALL = -6.85, FLOOR = 0.015;

// a heavy curtain in folds, hanging at x
function curtain(x, material) {
  const g = new THREE.PlaneGeometry(3.4, 11, 48, 1);
  const p = g.attributes.position;
  for (let i = 0; i < p.count; i++) p.setZ(i, Math.sin(p.getX(i) * 11) * 0.17 + Math.sin(p.getX(i) * 4.3) * 0.08);
  g.computeVertexNormals();
  const m = mesh(g, material, [x, 5.4, -4.4]);
  m.castShadow = false;
  return m;
}

export function goldenHall() {
  const mirror = new THREE.MeshStandardMaterial({ color: 0xfff2d8, metalness: 1, roughness: 0.08, flatShading: true, emissive: 0x2a2014 });
  const ball = mesh(new THREE.SphereGeometry(0.55, 22, 14), mirror, BALL.toArray());
  const cord = mesh(new THREE.CylinderGeometry(0.012, 0.012, 6, 5), new THREE.MeshBasicMaterial({ color: 0x3a2a14 }), [BALL.x, BALL.y + 3.5, BALL.z]);
  cord.castShadow = ball.castShadow = false;
  const velvet = new THREE.MeshStandardMaterial({ color: 0x5c0f0c, roughness: 0.82, emissive: 0x120201, side: THREE.DoubleSide });
  const curtains = [curtain(-7.6, velvet), curtain(7.4, velvet)];

  const map = canvasTex(64, 64, (x) => {
    const g = x.createRadialGradient(32, 32, 0, 32, 32, 32);
    g.addColorStop(0, "rgba(255,255,255,1)");
    g.addColorStop(0.45, "rgba(255,255,255,0.6)");
    g.addColorStop(1, "rgba(255,255,255,0)");
    x.fillStyle = g;
    x.fillRect(0, 0, 64, 64);
  });
  const spots = new THREE.InstancedMesh(new THREE.PlaneGeometry(0.34, 0.34), new THREE.MeshBasicMaterial({ map, color: 0xffe0a0, transparent: true, opacity: 0.55, depthWrite: false, blending: THREE.AdditiveBlending, toneMapped: false }), SPOTS);
  spots.frustumCulled = false;
  // where each little mirror looks, spread evenly over the ball
  const rays = Array.from({ length: SPOTS }, (_, i) => {
    const y = 1 - (2 * (i + 0.5)) / SPOTS;
    const r = Math.sqrt(1 - y * y), a = i * 2.39996;
    return { x: Math.cos(a) * r, y, z: Math.sin(a) * r };
  });
  const at = new THREE.Object3D();
  let turn = 0;
  function place() {
    const cos = Math.cos(turn), sin = Math.sin(turn);
    rays.forEach((ray, i) => {
      const x = ray.x * cos + ray.z * sin, z = ray.z * cos - ray.x * sin;
      // to the back wall or to the floor, whichever the ray meets first; the others are not seen
      const toWall = z < -0.05 ? (WALL - BALL.z) / z : Infinity;
      const toFloor = ray.y < -0.05 ? (FLOOR - BALL.y) / ray.y : Infinity;
      const far = Math.min(toWall, toFloor);
      at.position.set(BALL.x + x * far, BALL.y + ray.y * far, BALL.z + z * far);
      const seen = Number.isFinite(far) && Math.abs(at.position.x) < 12 && at.position.y < 12 && at.position.z < 5;
      if (!seen) at.position.copy(BALL);
      at.rotation.set(toFloor < toWall ? -Math.PI / 2 : 0, 0, 0);
      at.scale.setScalar(seen ? 1 : 0);
      at.updateMatrix();
      spots.setMatrixAt(i, at.matrix);
    });
    spots.instanceMatrix.needsUpdate = true;
  }
  place();
  return {
    objects: [ball, cord, ...curtains, spots],
    update(dt, music) {
      turn += Math.min(dt, 0.05) * (music.playing ? 0.3 : 0.1);
      ball.rotation.y = turn;
      place();
    },
  };
}
