// From aivis-one/DJMUXES@822ef83: show/skins/winter.js
// The winter things of the stage: the fir with its lights and star, presents, garlands, snow.
// The tiered pine with scalloped, drooping frills and its rows of bulbs follow christmas-scene
// (buildPine, Tree; MIT, Copyright (c) 2024-2026 Chrysovalantis Constantinou), rebuilt for this stage.
import * as THREE from "three";
import { ball, canvasTex, mesh } from "../fly/fly.js";
import { PLACES } from "../stage/layout.js";

const TIERS = [[0.55, 1.75, 1.7, 9, 0], [1.3, 1.45, 1.55, 8, 1.1], [2.05, 1.15, 1.35, 7, 2.3], [2.75, 0.85, 1.15, 6, 0.7], [3.35, 0.55, 0.95, 5, 1.9]];
const BULBS = [0xffc24a, 0xff4a5a, 0xfff0d0, 0x57c8ff];
// the same little world every time
const random = (seed) => () => ((seed = (seed * 48271) % 2147483647) / 2147483647);

const glowTexture = () => canvasTex(64, 64, (x) => {
  const g = x.createRadialGradient(32, 32, 0, 32, 32, 32);
  g.addColorStop(0, "rgba(255,255,255,1)");
  g.addColorStop(0.25, "rgba(255,255,255,0.55)");
  g.addColorStop(1, "rgba(255,255,255,0)");
  x.fillStyle = g;
  x.fillRect(0, 0, 64, 64);
});

// one frilly tier: the lower edge waves out and droops; deeper green inside, frost at the tips
function tier([y, radius, height, scallops, phase], material) {
  const g = new THREE.ConeGeometry(radius, height, 90, 12, true);
  const p = g.attributes.position;
  const colours = new Float32Array(p.count * 3);
  const dark = new THREE.Color(0x0b3a2c), light = new THREE.Color(0x23855a), frost = new THREE.Color(0xd8efe8), c = new THREE.Color();
  for (let i = 0; i < p.count; i++) {
    const x = p.getX(i), ly = p.getY(i), z = p.getZ(i);
    const t = (ly + height / 2) / height;
    const a = Math.atan2(z, x);
    const edge = 1 - THREE.MathUtils.smoothstep(t, 0, 0.35);
    const wave = Math.sin(a * scallops + phase);
    const k = 1 + 0.11 * wave * edge + 0.025 * Math.sin(a * 37 + t * 40);
    p.setXYZ(i, x * k, ly - 0.12 * (1 + wave) * edge, z * k);
    c.lerpColors(light, dark, THREE.MathUtils.smoothstep(t, 0.3, 0.95));
    if (t < 0.11 && wave > 0.45) c.lerp(frost, (wave - 0.45) * 1.6);
    c.toArray(colours, i * 3);
  }
  g.setAttribute("color", new THREE.BufferAttribute(colours, 3));
  g.computeVertexNormals();
  return mesh(g, material, [0, y + height / 2, 0]);
}

// many small things of one shape: items are [x, y, z, colour]
function dots(geometry, material, items) {
  const m = new THREE.InstancedMesh(geometry, material, items.length);
  const o = new THREE.Object3D();
  const c = new THREE.Color();
  items.forEach(([x, y, z, colour], i) => {
    o.position.set(x, y, z);
    o.updateMatrix();
    m.setMatrixAt(i, o.matrix);
    m.setColorAt(i, c.setHex(colour));
  });
  return m;
}

// soft halos round lamps
function halos(items, size, map) {
  const g = new THREE.BufferGeometry();
  const c = new THREE.Color();
  g.setAttribute("position", new THREE.Float32BufferAttribute(items.flatMap(([x, y, z]) => [x, y, z]), 3));
  g.setAttribute("color", new THREE.Float32BufferAttribute(items.flatMap(([, , , colour]) => c.setHex(colour).toArray()), 3));
  return new THREE.Points(g, new THREE.PointsMaterial({ map, size, vertexColors: true, transparent: true, opacity: 0.6, depthWrite: false, blending: THREE.AdditiveBlending }));
}

function fir(map) {
  const root = new THREE.Group();
  root.position.set(PLACES.fir.x, 0, PLACES.fir.z);
  const needles = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.75, side: THREE.DoubleSide, emissive: 0x04140e });
  root.add(mesh(new THREE.CylinderGeometry(0.2, 0.26, 0.9, 14), new THREE.MeshStandardMaterial({ color: 0x5a3520, roughness: 0.9 }), [0, 0.45, 0]));
  for (const t of TIERS) root.add(tier(t, needles));

  const bulbs = [], baubles = [];
  TIERS.forEach(([y, radius, height, scallops, phase], ti) => {
    for (let k = 0; k < scallops; k++) {
      const a = (Math.PI / 2 - phase + Math.PI * 2 * k) / scallops;
      bulbs.push([Math.cos(a) * radius * 1.12, y - 0.2, Math.sin(a) * radius * 1.12, BULBS[(bulbs.length + ti) % BULBS.length]]);
      const b = a + Math.PI / scallops, f = 0.26, r = radius * (1 - f) + 0.06;
      if (ti < 4 || k % 2) baubles.push([Math.cos(b) * r, y + f * height, Math.sin(b) * r, [0xd11f35, 0xf0b429, 0x3f7ad6][baubles.length % 3]]);
    }
  });
  const lamp = dots(new THREE.SphereGeometry(0.065, 12, 8), new THREE.MeshBasicMaterial({ toneMapped: false }), bulbs);
  const glass = dots(new THREE.SphereGeometry(0.13, 24, 16), new THREE.MeshPhysicalMaterial({ roughness: 0.15, metalness: 0.55, clearcoat: 1 }), baubles);
  const glows = [0, 1].map((n) => halos(bulbs.filter((_, i) => i % 2 === n), 0.55, map));
  root.add(lamp, glass, ...glows);

  const star = new THREE.Shape();
  for (let i = 0; i < 10; i++) {
    const r = i % 2 ? 0.15 : 0.36, a = Math.PI / 2 + (i * Math.PI) / 5;
    star[i ? "lineTo" : "moveTo"](Math.cos(a) * r, Math.sin(a) * r);
  }
  const gold = new THREE.MeshStandardMaterial({ color: 0xffd35a, emissive: 0xffa820, emissiveIntensity: 0.9, roughness: 0.3, metalness: 0.4 });
  root.add(mesh(new THREE.ExtrudeGeometry(star, { depth: 0.08, bevelThickness: 0.05, bevelSize: 0.03 }), gold, [0, 4.55, -0.04]));
  const shine = halos([[0, 4.55, 0.1, 0xffc860]], 1.9, map);
  root.add(shine);
  return { root, glows, shine };
}

function present([x, z, w, h, turn, paper, ribbon]) {
  const g = new THREE.Group();
  g.position.set(x, 0, z);
  g.rotation.y = turn;
  const wrap = new THREE.MeshStandardMaterial({ color: paper, roughness: 0.42, metalness: 0.15 });
  const silk = new THREE.MeshStandardMaterial({ color: ribbon, roughness: 0.25, metalness: 0.4 });
  g.add(mesh(new THREE.BoxGeometry(w, h, w), wrap, [0, h / 2, 0]));
  g.add(mesh(new THREE.BoxGeometry(w * 1.04, 0.09, w * 1.04), wrap, [0, h - 0.03, 0]));
  g.add(mesh(new THREE.BoxGeometry(w * 0.16, h * 1.03, w * 1.06), silk, [0, h / 2, 0]));
  g.add(mesh(new THREE.BoxGeometry(w * 1.06, h * 1.03, w * 0.16), silk, [0, h / 2, 0]));
  for (const s of [-1, 1]) {
    const bow = mesh(new THREE.TorusGeometry(w * 0.15, w * 0.045, 10, 24), silk, [s * w * 0.13, h + 0.1, 0]);
    bow.rotation.set(0, 0, s * 0.9);
    bow.scale.y = 0.65;
    g.add(bow);
  }
  g.add(ball(w * 0.08, silk, [0, h + 0.05, 0]));
  return g;
}

// two sagging strings of lamps across the back
function garlands(map) {
  const root = new THREE.Group();
  const lamps = [];
  const wire = new THREE.MeshBasicMaterial({ color: 0x1a1626 });
  for (const [z, y, sag, span, from] of [[-3.6, 6.3, 1.15, 4.3, -7.5], [-5.4, 5.3, 0.8, 3.1, -9]]) {
    const points = [];
    for (let i = 0; i <= 110; i++) {
      const x = from + i * 0.16;
      const s = (((x - from) / span) % 1) * 2 - 1;
      points.push(new THREE.Vector3(x, y - sag * (1 - s * s), z));
      if (i % 4 === 2) lamps.push([x, y - sag * (1 - s * s) - 0.1, z, BULBS[lamps.length % BULBS.length]]);
    }
    root.add(new THREE.Mesh(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(points), 220, 0.012, 4), wire));
  }
  const glow = halos(lamps, 0.5, map);
  root.add(dots(new THREE.SphereGeometry(0.07, 10, 8), new THREE.MeshBasicMaterial({ toneMapped: false }), lamps), glow);
  return { root, glow };
}

function snowfall(map) {
  const count = 520;
  const next = random(11);
  const at = new Float32Array(count * 3);
  for (let i = 0; i < count; i++) at.set([-8 + next() * 16, next() * 8, -5 + next() * 8], i * 3);
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.BufferAttribute(at, 3));
  const flakes = new THREE.Points(g, new THREE.PointsMaterial({ map, color: 0xdfeaff, size: 0.085, transparent: true, opacity: 0.75, depthWrite: false }));
  flakes.frustumCulled = false;
  let time = 0;
  return {
    flakes,
    update(dt) {
      time += dt;
      for (let i = 0; i < count; i++) {
        at[i * 3] += Math.sin(time * 0.7 + i) * 0.12 * dt;
        at[i * 3 + 1] -= (0.28 + (i % 7) * 0.035) * dt;
        if (at[i * 3 + 1] < 0) at[i * 3 + 1] += 8;
      }
      g.attributes.position.needsUpdate = true;
    },
  };
}

export function winter() {
  const map = glowTexture();
  const tree = fir(map);
  const strings = garlands(map);
  const snow = snowfall(map);
  const { x } = PLACES.fir;
  const presents = [
    [x - 1.15, 0.75, 0.75, 0.62, 0.35, 0xb3122e, 0xffd36a], [x + 0.2, 1.25, 0.55, 0.42, -0.3, 0x1c5fc4, 0xf4f6ff],
    [x + 1.1, 0.55, 0.62, 0.75, 0.6, 0x14804f, 0xd11f35], [x - 0.35, 1.35, 0.4, 0.3, 0.9, 0xe9e4ff, 0x8a3ad6],
  ].map(present);
  let time = 0;
  return {
    objects: [tree.root, strings.root, snow.flakes, ...presents],
    update(dt, music) {
      const step = Math.min(dt, 0.05);
      time += step;
      // the lamps breathe in two turns and lift with the bass: a swell, never a flash
      tree.glows.forEach((g, i) => (g.material.opacity = 0.45 + 0.2 * Math.sin(time * 1.7 + i * Math.PI) + 0.25 * music.bass));
      tree.shine.material.opacity = 0.5 + 0.2 * music.beat;
      strings.glow.material.opacity = 0.4 + 0.25 * music.level + 0.15 * Math.sin(time * 1.1);
      snow.update(step);
    },
  };
}
