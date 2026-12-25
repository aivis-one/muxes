// From aivis-one/DJMUXES@822ef83: show/fly/fly.js
// One fly standing on its hind legs. No knowledge of the page: a group, update(dt, music), a role.
// Facing +z, y up, floor at y=0; the fly's own right hand is at -x.
// The facet eyes, striped belly, wing outline and veins and the chitin colours come from FLY67
// (FlyModel, MIT, Copyright (c) 2026 Ruben Gexhaw; LICENSE.fly67.txt), reworked for an upright body.
// The wings and the joints of the legs of a real fly come from parts.js (parts.NOTICE.txt); the segmented
// abdomen is our own. The DJ and the MC are one fly in two sets of proportions (BODIES).
import * as THREE from "three";
import PARTS from "./parts.js";

// THE SWITCHES: the real fly's wings or the drawn ones; the segmented abdomen or the round one.
export const REAL_WINGS = true;
export const SEGMENTED_ABDOMEN = true;

const TAU = Math.PI * 2;
export const clamp = (x, a, b) => Math.max(a, Math.min(b, x));
const lerp = (a, b, t) => a + (b - a) * t;

// Where the imagined DJ table is, in the fly's own space: the hands work here.
export const DECK = { y: 1.17, x: 0.62, z: 0.86 };

// The DJ is a kind big fellow, the MC the slender Tsokotukha. Lengths of the arms are the same for both:
// the reach of the microphone, the decks and the clink does not change.
export const BODIES = {
  dj: {
    hip: 1.01, chest: [1.34, 1.06, 1.1], head: [1.13, 1.07, 1.1], eyeTilt: 0,
    belly: { scale: [1.2, 1.08, 1.14], y: 0.07, tilt: 0 },
    wing: { x: 0.18, scale: [1, 1], opacity: 0.6 },
    shoulder: 0.55, hand: 1.25,
    arm: [0.128, 0.1, 0.062], mid: [0.086, 0.066, 0.043], leg: [0.158, 0.12, 0.072],
    midRoot: 0.46, midHand: 0.7,
    thigh: 0.51, shin: 0.53, hipX: 0.36, foot: 0.68, knee: [0.8, 0, 0.6],
  },
  mc: {
    hip: 1.13, chest: [0.86, 0.94, 0.86], head: [0.99, 1.09, 1.02], eyeTilt: 0.14,
    belly: { scale: [0.8, 1.1, 0.8], y: -0.05, tilt: 0.24 },
    wing: { x: 0.12, scale: [1.18, 0.88], opacity: 0.48 },
    shoulder: 0.37, hand: 1,
    arm: [0.079, 0.061, 0.041], mid: [0.055, 0.044, 0.031], leg: [0.096, 0.073, 0.049],
    midRoot: 0.27, midHand: 0.44,
    thigh: 0.6, shin: 0.63, hipX: 0.2, foot: 0.4, knee: [1, 0, 0.12],
  },
};
// the fly's own colours, a house fly's; belly and chest multiply their vertex colours
const BASE_COLOURS = {
  dj: { chitin: 0x6d6a66, dark: 0x58514a, snout: 0xc0807a, belly: 0x77726a, sheen: 0xffd9a8 },
  mc: { chitin: 0x7a756e, dark: 0x605850, snout: 0xd08088, belly: 0x8a847a, sheen: 0xffd9a8 },
};

export function canvasTex(w, h, draw) {
  if (typeof document === "undefined") return new THREE.Texture(); // node tests: no canvas
  const c = document.createElement("canvas");
  c.width = w;
  c.height = h;
  draw(c.getContext("2d"), w, h);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = 4;
  return t;
}

export function mesh(geometry, material, position = [0, 0, 0], scale = [1, 1, 1]) {
  const m = new THREE.Mesh(geometry, material);
  m.position.set(...position);
  m.scale.set(...scale);
  m.castShadow = true;
  return m;
}
export const ball = (r, material, position, scale) => mesh(new THREE.SphereGeometry(r, 36, 24), material, position, scale);

// A tube along a curve whose radius goes from r0 to r1.
export function taperTube(points, r0, r1, segments = 24, sides = 10) {
  const curve = new THREE.CatmullRomCurve3(points.map((p) => new THREE.Vector3(...p)));
  const g = new THREE.TubeGeometry(curve, segments, 1, sides, false);
  const pos = g.attributes.position;
  const c = new THREE.Vector3();
  const v = new THREE.Vector3();
  for (let i = 0; i <= segments; i++) {
    curve.getPointAt(i / segments, c);
    const r = lerp(r0, r1, i / segments);
    for (let j = 0; j <= sides; j++) {
      const k = i * (sides + 1) + j;
      v.fromBufferAttribute(pos, k).sub(c).multiplyScalar(r).add(c);
      pos.setXYZ(k, v.x, v.y, v.z);
    }
  }
  return g;
}

// A damped spring: what hangs from the fly (belly, hat, beard) follows it late.
export class Spring {
  constructor(stiffness, damping) {
    this.k = stiffness;
    this.c = damping;
    this.x = 0;
    this.v = 0;
  }
  step(target, dt) {
    this.v += ((target - this.x) * this.k - this.v * this.c) * dt;
    this.x += this.v * dt;
    return this.x;
  }
}

const eyeTexture = () => canvasTex(512, 256, (x, w, h) => {
  x.fillStyle = "#b5141b";
  x.fillRect(0, 0, w, h);
  const r = 7;
  for (let j = 0; j < h / (r * 1.6) + 1; j++) {
    for (let i = 0; i < w / (r * 1.85) + 1; i++) {
      const cx = i * r * 1.85 + (j % 2) * r * 0.92;
      const cy = j * r * 1.6;
      const g = x.createRadialGradient(cx - 2, cy - 2, 0.5, cx, cy, r);
      g.addColorStop(0, "#ff6a5c");
      g.addColorStop(0.65, "#d61f27");
      g.addColorStop(1, "#7c0b12");
      x.fillStyle = g;
      x.beginPath();
      x.arc(cx, cy, r * 0.95, 0, TAU);
      x.fill();
    }
  }
  // the dark spot a compound eye seems to look with; u=0.25 is the front of the sphere
  const spot = x.createRadialGradient(w * 0.25, h * 0.52, 4, w * 0.25, h * 0.52, 50);
  spot.addColorStop(0, "rgba(25,0,6,0.95)");
  spot.addColorStop(0.6, "rgba(45,0,10,0.75)");
  spot.addColorStop(1, "rgba(60,0,10,0)");
  x.fillStyle = spot;
  x.fillRect(0, 0, w, h);
});

const bellyTexture = () => canvasTex(512, 256, (x, w, h) => {
  x.fillStyle = "#c08a4e";
  x.fillRect(0, 0, w, h);
  x.fillStyle = "#3a2417";
  for (const [y, t] of [[0.36, 0.07], [0.52, 0.08], [0.68, 0.08], [0.83, 0.17]]) x.fillRect(0, y * h, w, t * h);
  const g = x.createRadialGradient(0, 0, 0, 0, 0, 1);
  g.addColorStop(0, "rgba(240,205,140,1)");
  g.addColorStop(0.75, "rgba(232,190,122,0.96)");
  g.addColorStop(1, "rgba(232,190,122,0)");
  x.save();
  x.translate(w * 0.25, h * 0.56);
  x.scale(w * 0.15, h * 0.46);
  x.fillStyle = g;
  x.beginPath();
  x.arc(0, 0, 1, 0, TAU);
  x.fill();
  x.restore();
  x.strokeStyle = "rgba(120,75,35,0.55)";
  x.lineWidth = 4;
  for (const y of [0.42, 0.57, 0.72]) {
    x.beginPath();
    x.moveTo(w * 0.15, h * y);
    x.quadraticCurveTo(w * 0.25, h * (y + 0.05), w * 0.35, h * y);
    x.stroke();
  }
});

const wingTexture = () => canvasTex(512, 192, (x, w, h) => {
  x.fillStyle = "rgba(190,215,255,0.34)";
  x.fillRect(0, 0, w, h);
  x.strokeStyle = "rgba(235,240,255,0.85)";
  x.lineWidth = 3;
  x.lineCap = "round";
  x.beginPath(); // the rim, along the outline of wingGeometry()
  const at = (px, py) => [(px / 2.45) * w, (1 - (py + 0.5) / 1.02) * h];
  x.moveTo(...at(0, 0));
  x.bezierCurveTo(...at(0.5, 0.42), ...at(1.9, 0.55), ...at(2.3, 0.12));
  x.bezierCurveTo(...at(2.45, -0.2), ...at(1.8, -0.5), ...at(0.9, -0.36));
  x.bezierCurveTo(...at(0.4, -0.26), ...at(0.1, -0.1), ...at(0, 0));
  x.lineWidth = 7;
  x.stroke();
  x.lineWidth = 3;
  const veins = [[0.02, 0.5, 0.98, 0.42], [0.02, 0.5, 0.9, 0.75], [0.02, 0.5, 0.95, 0.2], [0.05, 0.5, 0.7, 0.9], [0.35, 0.45, 0.4, 0.78], [0.6, 0.3, 0.62, 0.62]];
  for (const [a, b, c, d] of veins) {
    x.beginPath();
    x.moveTo(a * w, b * h);
    x.quadraticCurveTo(((a + c) / 2) * w, ((b + d) / 2) * h - 8, c * w, d * h);
    x.stroke();
  }
});

function wingShape() {
  const s = new THREE.Shape();
  s.moveTo(0, 0);
  s.bezierCurveTo(0.5, 0.42, 1.9, 0.55, 2.3, 0.12);
  s.bezierCurveTo(2.45, -0.2, 1.8, -0.5, 0.9, -0.36);
  s.bezierCurveTo(0.4, -0.26, 0.1, -0.1, 0, 0);
  return s;
}

function wingGeometry() {
  const g = new THREE.ShapeGeometry(wingShape(), 24);
  const pos = g.attributes.position;
  const uv = g.attributes.uv;
  for (let i = 0; i < pos.count; i++) uv.setXY(i, pos.getX(i) / 2.45, (pos.getY(i) + 0.5) / 1.02);
  return g;
}

// parts.js back into numbers: Int16 places in its unit, Uint16 triangles
const numbers = (Type, text) => new Type(Uint8Array.from(atob(text), (c) => c.charCodeAt(0)).buffer);
function partGeometry({ points, faces }) {
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.BufferAttribute(Float32Array.from(numbers(Int16Array, points), (v) => v * PARTS.unit), 3));
  g.setIndex(new THREE.BufferAttribute(numbers(Uint16Array, faces), 1));
  g.computeVertexNormals();
  return g;
}

// The segmented abdomen: a closed loft with a fruit fly's proportions. A waist under the chest, the widest
// a third of the way down, a blunt tail leaning back, and plates that each lap over the next.
const OUTLINE = [[0, 0.36], [0.23, 0.32], [0.39, 0.22], [0.485, 0.05], [0.5, -0.14], [0.45, -0.32], [0.34, -0.48], [0.21, -0.61], [0.11, -0.672], [0, -0.69]]; // [half width, height]
const PLATES = [0, 0.27, 0.46, 0.63, 0.77, 0.88, 1]; // where each begins along the outline; the first is inside the chest
const STEPS = [0, 0.1, 0.22, 0.36, 0.5, 0.63, 0.74, 0.82, 0.88, 0.93, 0.97]; // rings within a plate, close at its lip
const SIDES = 44;

function abdomenGeometry() {
  const outline = new THREE.SplineCurve(OUTLINE.map(([r, y]) => new THREE.Vector2(r, y)));
  const lip = new THREE.Color(0x767680), plain = new THREE.Color(0xffffff), c = new THREE.Color();
  const places = [], colours = [], faces = [], at = new THREE.Vector2();
  const lean = (y) => 0.24 * Math.max(0, 0.1 - y) ** 2;
  const point = (x, y, z, shade) => {
    places.push(x, y, z - lean(y));
    colours.push(...c.lerpColors(lip, plain, shade).toArray());
  };
  point(0, OUTLINE[0][1], 0, 1);
  let rings = 0;
  for (let i = 0; i < PLATES.length - 1; i++) {
    for (const s of STEPS) {
      const u = lerp(PLATES[i], PLATES[i + 1], s);
      if (u === 0) continue;
      outline.getPointAt(u, at);
      // a plate swells towards its lip and drops under it to the next one
      const swell = THREE.MathUtils.smoothstep(s, 0, 0.76) * (1 - THREE.MathUtils.smoothstep(s, 0.76, 1));
      const r = at.x * (i < PLATES.length - 2 ? 1 + 0.058 * (swell - 0.5) : 1);
      // a darker band along each lip, the tail a little darker: the plates read from far off
      const shade = (i < 4 ? 1 : 0.75) * (1 - 0.95 * THREE.MathUtils.smoothstep(s, 0.6, 0.78));
      for (let j = 0; j < SIDES; j++) {
        const a = (j / SIDES) * TAU;
        point(Math.sin(a) * r * 1.06, at.y, Math.cos(a) * r * 0.93, shade);
      }
      rings++;
    }
  }
  point(0, OUTLINE.at(-1)[1], 0, 0.55);
  const vertex = (ring, j) => 1 + ring * SIDES + (j % SIDES), tail = places.length / 3 - 1;
  for (let j = 0; j < SIDES; j++) {
    faces.push(0, vertex(0, j), vertex(0, j + 1), vertex(rings - 1, j), tail, vertex(rings - 1, j + 1));
    for (let i = 0; i < rings - 1; i++) {
      faces.push(vertex(i, j), vertex(i + 1, j), vertex(i, j + 1), vertex(i, j + 1), vertex(i + 1, j), vertex(i + 1, j + 1));
    }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(places, 3));
  g.setAttribute("color", new THREE.Float32BufferAttribute(colours, 3));
  g.setIndex(faces);
  g.computeVertexNormals();
  return g;
}

// the box of the real wing's outline: its picture is drawn over it
const span = (k) => [Math.min(...PARTS.wing.outline.map((p) => p[k])), Math.max(...PARTS.wing.outline.map((p) => p[k]))];
function realWingGeometry() {
  const g = partGeometry(PARTS.wing);
  const [x0, x1] = span(0), [y0, y1] = span(1);
  const p = g.attributes.position;
  const uv = Float32Array.from({ length: p.count * 2 }, (_, i) => (i % 2 ? (p.getY(i >> 1) - y0) / (y1 - y0) : (p.getX(i >> 1) - x0) / (x1 - x0)));
  g.setAttribute("uv", new THREE.BufferAttribute(uv, 2));
  return g;
}

// the veins of a fly's wing, inside the real outline
const veinTexture = () => canvasTex(1024, 512, (x, w, h) => {
  const [x0, x1] = span(0), [y0, y1] = span(1);
  const outline = PARTS.wing.outline.map(([px, py]) => [((px - x0) / (x1 - x0)) * w, (1 - (py - y0) / (y1 - y0)) * h]);
  const path = () => {
    x.beginPath();
    outline.forEach(([px, py], i) => x[i ? "lineTo" : "moveTo"](px, py));
    x.closePath();
  };
  // where the wing begins and ends, top and bottom, at u of its length
  const edge = (u) => {
    const at = u * w, found = [];
    outline.forEach(([ax, ay], i) => {
      const [bx, by] = outline[(i + 1) % outline.length];
      if ((ax - at) * (bx - at) <= 0 && ax !== bx) found.push(ay + ((by - ay) * (at - ax)) / (bx - ax));
    });
    return found.length ? [Math.min(...found), Math.max(...found)] : [h / 2, h / 2];
  };
  path();
  x.fillStyle = "rgba(190,215,255,0.34)";
  x.fill();
  x.strokeStyle = "rgba(235,240,255,0.95)";
  x.lineCap = "round";
  x.lineWidth = 9;
  x.stroke();
  // t: 0 at the leading edge, 1 at the trailing one
  const vein = (from, to, t0, t1, width) => {
    x.lineWidth = width;
    x.beginPath();
    for (let k = 0; k <= 24; k++) {
      const u = from + ((to - from) * k) / 24;
      const [top, bottom] = edge(u);
      x[k ? "lineTo" : "moveTo"](u * w, top + (bottom - top) * (t0 + (t1 - t0) * (k / 24) ** 0.7));
    }
    x.stroke();
  };
  x.save();
  path();
  x.clip();
  vein(0.02, 0.99, 0.5, 0.08, 7);
  vein(0.04, 0.97, 0.5, 0.24, 5);
  vein(0.06, 0.99, 0.5, 0.48, 5);
  vein(0.08, 0.95, 0.5, 0.74, 4);
  vein(0.1, 0.66, 0.52, 0.97, 4);
  vein(0.34, 0.36, 0.3, 0.5, 4);
  vein(0.61, 0.64, 0.45, 0.68, 4);
  x.restore();
});

// Short stiff hairs on an ellipsoid: what makes the silhouette a fly and not a ball.
function bristles(material, radii, count, keep, length = 0.11, width = 0.009) {
  const g = new THREE.ConeGeometry(width, length, 4);
  g.translate(0, length * 0.4, 0);
  const inst = new THREE.InstancedMesh(g, material, count);
  const o = new THREE.Object3D();
  const n = new THREE.Vector3();
  const up = new THREE.Vector3(0, 1, 0);
  let placed = 0;
  for (let i = 0; i < count * 8 && placed < count; i++) {
    const y = 1 - (2 * (i + 0.5)) / (count * 8);
    const a = i * 2.39996;
    const r = Math.sqrt(1 - y * y);
    n.set(Math.cos(a) * r, y, Math.sin(a) * r);
    if (!keep(n)) continue;
    o.position.set(n.x * radii[0], n.y * radii[1], n.z * radii[2]);
    n.y += 0.35; // combed up and back
    n.z -= 0.35;
    o.quaternion.setFromUnitVectors(up, n.normalize());
    o.scale.setScalar(0.65 + ((placed * 37) % 11) / 20);
    o.updateMatrix();
    inst.setMatrixAt(placed++, o.matrix);
  }
  inst.count = placed;
  return inst;
}

// many geometries as one, so that a limb or a feeler is one draw call
export function merge(list) {
  const places = [], normals = [], faces = [];
  let first = 0;
  for (const g of list) {
    const p = g.attributes.position;
    places.push(...p.array);
    normals.push(...g.attributes.normal.array);
    const index = g.index?.array ?? Array.from({ length: p.count }, (_, i) => i);
    for (const i of index) faces.push(first + i);
    first += p.count;
    g.dispose();
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(places, 3));
  g.setAttribute("normal", new THREE.Float32BufferAttribute(normals, 3));
  g.setIndex(faces);
  return g;
}

// a thin pointed hair or claw from a place towards a way
const toward = new THREE.Vector3(), yUp = new THREE.Vector3(0, 1, 0), turnTo = new THREE.Quaternion();
function spike(from, way, length, width, sides = 3) {
  const g = new THREE.ConeGeometry(width, length, sides, 1, true);
  g.translate(0, length / 2, 0);
  g.applyQuaternion(turnTo.setFromUnitVectors(yUp, toward.set(...way).normalize()));
  return g.translate(...from);
}
const knob = (r, at, scale = [1, 1, 1]) => new THREE.SphereGeometry(r, 12, 8).scale(...scale).translate(...at);

// A joint of the real leg, from (0,0,0) to (0,length,0), as thick in its middle as asked.
function joint(part, length, radius) {
  const g = partGeometry(part);
  const p = g.attributes.position;
  let sum = 0, n = 0;
  for (let i = 0; i < p.count; i++) {
    if (p.getY(i) > 0.2 && p.getY(i) < 0.8) (sum += Math.hypot(p.getX(i), p.getZ(i))), n++;
  }
  const wide = radius / (sum / n);
  g.scale(wide, length, wide);
  g.computeVertexNormals();
  return g;
}

// bristles along a joint, leaning towards its far end; the same on every run
function hairy(g, count, length, seed) {
  const p = g.attributes.position, n = g.attributes.normal, hairs = [];
  let next = seed;
  const random = () => (next = (next * 16807) % 2147483647) / 2147483647;
  for (let k = 0; k < count; k++) {
    const i = Math.floor(random() * p.count);
    const long = length * (0.6 + random() * 0.8);
    hairs.push(spike([p.getX(i), p.getY(i), p.getZ(i)], [n.getX(i), n.getY(i) + 0.9, n.getZ(i)], long, long * 0.09));
  }
  return hairs;
}

// the thigh with its knee, and the shin with its ankle: each one mesh from its root at (0,0,0) along +y
function thigh(part, length, [r0, r1], seed) {
  const g = joint(part, length, r0);
  return merge([g, ...hairy(g, 26, r0 * 0.6, seed), knob(r0 * 0.9, [0, 0, 0]), knob(r1 * 0.74, [0, length, 0], [1, 1.7, 1])]);
}
function shin(part, length, [, r1, r2], seed) {
  const g = joint(part, length, r1);
  const whole = merge([g, ...hairy(g, 34, r1 * 0.65, seed), knob(r1 * 0.66, [0, 0, 0], [1, 1.6, 1]), knob(r2 * 0.95, [0, length, 0])]);
  // towards the ankle it draws in, as a real shin does: thick and bent there, it came out through a boot
  const p = whole.attributes.position;
  for (let i = 0; i < p.count; i++) {
    const wide = Math.hypot(p.getX(i), p.getZ(i));
    const near = 1 - THREE.MathUtils.smoothstep(length - p.getY(i), 0.2, 0.3);
    if (near > 0 && wide > r1 * 0.8) {
      const to = lerp(wide, r1 * 0.8, near) / wide;
      p.setXYZ(i, p.getX(i) * to, p.getY(i), p.getZ(i) * to);
    }
  }
  whole.computeVertexNormals();
  return whole;
}

// A tarsus of five joints along a path, two claws and two pads at its end; `palm` is the side they grip.
function tarsus(parts, path, radius, palm, seed, claw = 1) {
  const list = [], from = new THREE.Vector3(), way = new THREE.Vector3(), side = new THREE.Vector3(), grip = new THREE.Vector3(...palm);
  for (let i = 0; i < 5; i++) {
    from.set(...path[i]);
    way.set(...path[i + 1]).sub(from);
    const r = radius * (1 - i * 0.05);
    const g = joint(parts[i], way.length(), r);
    const hairs = hairy(g, 5, r * 0.8, seed + i);
    const at = turnTo.setFromUnitVectors(yUp, way.clone().normalize()).clone();
    for (const piece of [g, ...hairs, knob(r * 0.82, [0, 0, 0])]) list.push(piece.applyQuaternion(at).translate(...path[i]));
  }
  const tip = path[5];
  way.set(...tip).sub(from.set(...path[4])).normalize();
  grip.addScaledVector(way, -grip.dot(way)).normalize();
  side.crossVectors(way, grip);
  for (const k of [-1, 1]) {
    const out = way.clone().addScaledVector(side, k * 0.7).normalize();
    const elbow = from.set(...tip).addScaledVector(out, radius * 1.3).toArray();
    list.push(spike(tip, out.toArray(), radius * 1.9 * claw, radius * 0.55, 5));
    list.push(spike(elbow, out.clone().multiplyScalar(0.3).add(grip).normalize().toArray(), radius * 1.6 * claw, radius * 0.36, 5));
    list.push(knob(radius * 0.78, from.set(...tip).addScaledVector(side, k * radius * 0.6).addScaledVector(grip, radius * 0.55).toArray(), [1, 0.8, 1]));
  }
  return merge(list);
}

// a path of five steps from the wrist, each leaning `lean` degrees from +y towards +z
const bent = (lengths, leans) => lengths.reduce((path, length, i) => {
  const [x, y, z] = path[i], a = (leans[i] * Math.PI) / 180;
  return [...path, [x, y + Math.cos(a) * length, z + Math.sin(a) * length]];
}, [[0, 0, 0]]);
// relaxed; curled round the stem of a glass or a microphone held along +y; laid on the floor as a foot
const OPEN = bent([0.12, 0.085, 0.07, 0.065, 0.07], [-4, 8, 22, 40, 62]);
const FIST = [[0, 0, 0], [0.095, 0.035, 0.015], [0.055, 0.075, 0.095], [-0.05, 0.11, 0.092], [-0.102, 0.145, 0], [-0.052, 0.18, -0.085]];
const FOOT = [[0, 0, 0], [0, -0.038, 0.074], [0, -0.056, 0.134], [0, -0.06, 0.188], [0, -0.06, 0.234], [0, -0.06, 0.28]];

// A short feathery feeler: a thick drooping third joint and a plumed bristle out to the side.
function feeler(s) {
  const list = [
    taperTube([[0, 0, 0], [s * 0.012, 0.045, 0.06], [s * 0.025, 0.065, 0.1]], 0.026, 0.032, 6, 8),
    knob(0.04, [s * 0.028, 0.065, 0.105]),
    taperTube([[s * 0.028, 0.065, 0.105], [s * 0.042, 0.03, 0.15], [s * 0.05, -0.035, 0.165]], 0.036, 0.048, 8, 12),
    knob(0.048, [s * 0.05, -0.035, 0.165], [1, 1.2, 1]),
  ];
  const points = [[s * 0.05, 0.05, 0.16], [s * 0.085, 0.2, 0.21], [s * 0.16, 0.34, 0.2], [s * 0.27, 0.43, 0.15]];
  const curve = new THREE.CatmullRomCurve3(points.map((v) => new THREE.Vector3(...v)));
  list.push(taperTube(points, 0.024, 0.01, 16, 6));
  for (let i = 1; i <= 5; i++) {
    const at = curve.getPointAt(i / 5.4), along = curve.getTangentAt(i / 5.4);
    for (const k of [-1, 1]) {
      const way = [along.x * 0.7 - k * along.y * 0.75, along.y * 0.7 + k * along.x * 0.75, along.z * 0.5];
      list.push(spike(at.toArray(), way, 0.15 - i * 0.012, 0.013));
    }
  }
  return merge(list);
}

// Where the brows run over the eyes, in a head's space.
export const brow = (s) => [[s * 0.07, 0.43, 0.6], [s * 0.27, 0.55, 0.62], [s * 0.5, 0.55, 0.54], [s * 0.71, 0.4, 0.4]];

// The DJ's own headphones: a cup on each side of the head, the band over its back.
function headphones(accent) {
  const shell = new THREE.MeshPhysicalMaterial({ color: 0x17171d, roughness: 0.3, metalness: 0.5, clearcoat: 1 });
  const black = [taperTube([[-0.8, 0.12, -0.04], [-0.66, 0.46, -0.2], [0, 0.62, -0.36], [0.66, 0.46, -0.2], [0.8, 0.12, -0.04]], 0.05, 0.05, 40, 10)];
  const bright = [];
  for (const s of [-1, 1]) {
    const cup = (g, x) => g.rotateZ(Math.PI / 2).translate(s * x, 0, -0.03);
    black.push(cup(new THREE.CylinderGeometry(0.19, 0.22, 0.14, 28), 0.82 ));
    black.push(new THREE.TorusGeometry(0.165, 0.062, 10, 28).rotateY(Math.PI / 2).translate(s * 0.73, 0, -0.03));
    bright.push(new THREE.TorusGeometry(0.125, 0.024, 8, 28).rotateY(Math.PI / 2).translate(s * 0.895, 0, -0.03));
    bright.push(knob(0.052, [s * 0.89, 0, -0.03], [0.5, 1, 1]));
  }
  const g = new THREE.Group();
  g.add(mesh(merge(black), shell), mesh(merge(bright), accent));
  return g;
}

// the thorax, with four dark stripes down its back and up its front
function chestGeometry() {
  const g = new THREE.SphereGeometry(0.42, 48, 32);
  const p = g.attributes.position, colours = [];
  for (let i = 0; i < p.count; i++) {
    const x = Math.abs(p.getX(i)) / 0.42, y = p.getY(i) / 0.42;
    const band = (at, width) => 1 - THREE.MathUtils.smoothstep(Math.abs(x - at), width * 0.6, width);
    const stripe = Math.max(band(0.17, 0.09), band(0.52, 0.11)) * THREE.MathUtils.smoothstep(y, -0.45, -0.1);
    const v = 1 - stripe * 0.86;
    colours.push(v, v, v);
  }
  g.setAttribute("color", new THREE.Float32BufferAttribute(colours, 3));
  return g;
}

const UP = new THREE.Vector3(0, 1, 0);
const tA = new THREE.Vector3();
const tB = new THREE.Vector3();
const tC = new THREE.Vector3();

// Two bones reaching from a root to a target, the joint bent towards `pole`.
class Limb {
  constructor(parent, l1, l2, radii, parts, material, seed) {
    this.l1 = l1;
    this.l2 = l2;
    this.upper = mesh(thigh(parts.femur, l1, radii, seed), material);
    this.lower = mesh(shin(parts.tibia, l2, radii, seed + 1), material);
    parent.add(this.upper, this.lower);
    this.root = new THREE.Vector3();
    this.mid = new THREE.Vector3();
    this.end = new THREE.Vector3();
    this.dir = new THREE.Vector3();
  }
  solve(target, pole) {
    const { root, mid, end, l1, l2 } = this;
    tA.subVectors(target, root);
    const d = clamp(tA.length(), Math.abs(l1 - l2) + 0.01, l1 + l2 - 0.005);
    if (tA.lengthSq() < 1e-8) tA.set(0, -1, 0);
    tA.normalize();
    end.copy(root).addScaledVector(tA, d);
    const along = (l1 * l1 - l2 * l2 + d * d) / (2 * d);
    const out = Math.sqrt(Math.max(0, l1 * l1 - along * along));
    tB.copy(pole).addScaledVector(tA, -pole.dot(tA));
    if (tB.lengthSq() < 1e-8) tB.set(0, 0, 1);
    mid.copy(root).addScaledVector(tA, along).addScaledVector(tB.normalize(), out);
    this.place(this.upper, root, mid);
    this.place(this.lower, mid, end);
  }
  place(bone, from, to) {
    tC.subVectors(to, from);
    const length = tC.length();
    bone.position.copy(from);
    bone.quaternion.setFromUnitVectors(UP, tC.divideScalar(length || 1));
    this.dir.copy(tC);
  }
}

export class Fly {
  constructor({ role = "dj", wings = REAL_WINGS, abdomen = SEGMENTED_ABDOMEN } = {}) {
    this.role = role; // "dj" works the decks; "mc" has a microphone and the slender body
    const build = (this.build = BODIES[role] ?? BODIES.dj);
    this.base = BASE_COLOURS[role] ?? BASE_COLOURS.dj;
    this.talking = false;
    const chitin = new THREE.MeshPhysicalMaterial({ color: this.base.chitin, roughness: 0.34, metalness: 0.42, clearcoat: 0.5, clearcoatRoughness: 0.25, sheen: 0.6, sheenColor: this.base.sheen, sheenRoughness: 0.4 });
    const chest = chitin.clone();
    chest.vertexColors = true;
    const dark = new THREE.MeshStandardMaterial({ color: this.base.dark, roughness: 0.38, metalness: 0.4 });
    const belly = new THREE.MeshPhysicalMaterial({ ...(abdomen ? { vertexColors: true, color: this.base.belly } : { map: bellyTexture() }), roughness: 0.3, metalness: 0.5, clearcoat: 0.45, clearcoatRoughness: 0.3 });
    const eyeMap = eyeTexture();
    const eye = new THREE.MeshPhysicalMaterial({ map: eyeMap, roughness: 0.16, clearcoat: 1, clearcoatRoughness: 0.04, emissive: 0x8a1010, emissiveMap: eyeMap });
    const glint = new THREE.MeshBasicMaterial({ color: 0xffffff, toneMapped: false });
    const snout = new THREE.MeshPhysicalMaterial({ color: this.base.snout, roughness: 0.45, clearcoat: 0.4 });
    const mouth = new THREE.MeshStandardMaterial({ color: 0x1c0507, roughness: 0.6, side: THREE.DoubleSide });
    const wing = new THREE.MeshPhysicalMaterial({
      map: wings ? veinTexture() : wingTexture(), transparent: true, opacity: build.wing.opacity, side: THREE.DoubleSide, depthWrite: false,
      roughness: 0.15, iridescence: 1, iridescenceIOR: 1.35, iridescenceThicknessMinimum: 200, iridescenceThicknessMaximum: 600, emissive: 0x2a3a66,
    });
    // the end of every leg: its own, so that a costume may cover it
    const paw = dark.clone();
    this.materials = { chitin, chest, dark, paw, belly, eye, glint, snout, mouth, wing };

    this.group = new THREE.Group();
    this.body = new THREE.Group(); // the hips: bob and sway
    this.body.position.y = build.hip;
    this.torso = new THREE.Group(); // chest, wings, head: leans from the hips
    this.group.add(this.body);
    this.body.add(this.torso);

    // the belly: round, or a fly's segmented abdomen
    this.abdomen = new THREE.Group();
    this.abdomen.position.set(0, 0.16, -0.02);
    const [bx, by, bz] = build.belly.scale;
    this.belly = abdomen ? mesh(abdomenGeometry(), belly, [0, 0, 0], [bx, by, bz]) : ball(0.5, belly, [0, 0, 0], [1.06 * bx, 1.04 * by, 0.96 * bz]);
    this.belly.position.y = build.belly.y;
    this.belly.rotation.x = build.belly.tilt; // her tail stands out behind
    this.abdomen.add(this.belly);
    this.body.add(this.abdomen);
    // thorax, with sparse long bristles on its back and shoulders
    const [cx, cy, cz] = build.chest;
    this.torso.add(mesh(chestGeometry(), chest, [0, 0.7, -0.02], [1.12 * cx, 1.02 * cy, 0.92 * cz]));
    const thoraxHair = bristles(dark, [0.46 * cx, 0.42 * cy, 0.38 * cz], 80, (n) => n.z < 0.05 && n.y > -0.2, 0.17, 0.011);
    thoraxHair.position.set(0, 0.7, -0.02);
    this.torso.add(thoraxHair);

    this.buildHead();

    const wg = wings ? realWingGeometry() : wingGeometry();
    // the rim of a wing in its own space, for what a skin draws along it
    this.wingOutline = wings ? PARTS.wing.outline : wingShape().getPoints(10).slice(0, -1).map((p) => [p.x, p.y]);
    this.wings = [-1, 1].map((s) => {
      const base = new THREE.Group();
      base.position.set(s * build.wing.x, 0.86, -0.4 * cz);
      const w = mesh(wg, wing);
      w.castShadow = false;
      const [wx, wy] = build.wing.scale;
      w.scale.set(...(wings ? [s * wx, wy, 1] : [s * 0.66 * wx, 0.78 * wy, 1]));
      base.add(w);
      this.torso.add(base);
      return { base, s };
    });

    // [right, left] throughout: s = -1 is the fly's right (-x)
    const sides = [-1, 1];
    const { front, hind } = PARTS.legs;
    this.arms = sides.map((s, i) => new Limb(this.group, 0.66, 0.66, build.arm, front, dark, 11 + i * 10));
    this.mids = sides.map((s, i) => new Limb(this.group, 0.36, 0.34, build.mid, front, dark, 31 + i * 10));
    this.legs = sides.map((s, i) => new Limb(this.group, build.thigh, build.shin, build.leg, hind, dark, 51 + i * 10));

    // a hand is the end of a leg: open, or curled round what it holds
    const hand = (radius, size, seed, holds) => {
      const h = new THREE.Group();
      const open = mesh(tarsus(front.tarsus, OPEN, radius, [0, 0, 1], seed), paw);
      const fist = mesh(tarsus(front.tarsus, FIST, radius, [1, 0, 0], seed), paw);
      h.add(open, fist);
      h.userData = { open, fist, rest: holds };
      this.grip(h);
      h.scale.setScalar(size);
      this.group.add(h);
      return h;
    };
    const foot = () => {
      const f = new THREE.Group();
      f.add(mesh(tarsus(hind.tarsus, FOOT, build.leg[2] * 0.95, [0, -1, 0], 91, 0.75), paw));
      this.group.add(f);
      return f;
    };
    const [handR, handL] = [hand(build.arm[2] * 1.04, build.hand, 71, role === "mc"), hand(build.arm[2] * 1.04, build.hand, 77, false)];
    const [midR, midL] = [hand(build.mid[2] * 1.25, build.hand * 0.66, 81, false), hand(build.mid[2] * 1.25, build.hand * 0.66, 87, false)];
    const [footR, footL] = [foot(), foot()];
    // the end of the shin, turned as the shin lies: for what is worn up the leg
    const [ankleR, ankleL] = [new THREE.Group(), new THREE.Group()];
    this.group.add(ankleR, ankleL);
    this.anchors = { head: this.head, torso: this.torso, handR, handL, midR, midL, footR, footL, ankleR, ankleL };
    if (role === "mc") this.buildMc();
    else this.buildDj();
    this.dyed = this.materials; // what is on its meshes now

    // dance state
    this.time = 0;
    this.phase = 0; // in beats; a beat falls on every whole number
    this.period = 60 / 124;
    this.correction = 0;
    this.sinceOnset = 9;
    this.lastBeat = 0;
    this.energy = 0.8;
    this.weights = { knob: 0, ear: 0, both: 0, idle: 0, talk: 0 };
    this.bellySpring = new Spring(170, 11);
    this.bellySpring.x = build.hip;

    // scratch vectors
    this.v = Array.from({ length: 8 }, () => new THREE.Vector3());
    this.update(0, { level: 0.4, bass: 0.5, beat: 0, playing: true });
  }

  buildHead() {
    const { chitin, dark, eye, glint, snout, mouth } = this.materials;
    const head = (this.head = new THREE.Group());
    head.position.set(0, 1.4, 0.05);
    head.scale.set(...this.build.head);
    this.torso.add(head);
    head.add(ball(0.5, chitin, [0, -0.02, -0.05], [1.12, 0.94, 0.9]));
    // bristles on the back of the head and a few on its crown
    const hair = bristles(dark, [0.54, 0.45, 0.43], 60, (n) => n.z < -0.25 || (n.y > 0.75 && n.z < 0.3), 0.15, 0.01);
    hair.position.set(0, -0.02, -0.05);
    head.add(hair);

    const R = 0.39;
    const scale = [0.95, 1.1, 0.88];
    this.lids = [-1, 1].map((s) => {
      const e = new THREE.Group();
      e.position.set(s * 0.355, 0.08, 0.27);
      e.rotation.y = s * 0.12;
      e.add(ball(R, eye, [0, 0, 0], scale));
      // two catchlights: what makes the eye read as glossy across a room
      for (const [x, y, r] of [[-0.34, 0.42, 0.062], [0.3, -0.3, 0.026]]) {
        const z = Math.sqrt(1 - x * x - y * y);
        e.add(ball(r, glint, [x * R * scale[0], y * R * scale[1], z * R * scale[2]], [1, 1, 0.35]));
      }
      const shell = new THREE.Group();
      shell.scale.set(...scale);
      const lid = mesh(new THREE.SphereGeometry(R * 1.035, 36, 12, 0, TAU, 0, Math.PI * 0.245), chitin);
      const rim = mesh(new THREE.TorusGeometry(R * 1.035 * Math.sin(Math.PI * 0.245), 0.012, 8, 48), dark, [0, R * 1.035 * Math.cos(Math.PI * 0.245), 0]);
      rim.rotation.x = Math.PI / 2;
      lid.add(rim);
      shell.add(lid);
      e.add(shell);
      head.add(e);
      return { lid, s };
    });

    // feelers do the eyebrows' work
    this.antennae = [-1, 1].map((s) => {
      const a = new THREE.Group();
      a.position.set(s * 0.055, 0.27, 0.5);
      a.add(mesh(feeler(s), chitin));
      head.add(a);
      return a;
    });

    // a fly's short proboscis, ending in two soft lips
    this.snout = new THREE.Group();
    this.snout.position.set(0, -0.19, 0.4);
    this.snout.add(mesh(merge([taperTube([[0, 0.02, 0], [0, -0.01, 0.17], [0, -0.075, 0.27]], 0.105, 0.064, 12, 16), knob(0.075, [0, -0.012, 0.165])]), chitin));
    this.snout.add(mesh(merge([-1, 1].map((k) => knob(0.088, [k * 0.062, -0.102, 0.29], [1.05, 0.66, 1]))), snout));
    head.add(this.snout);
    // a chin with a lopsided open grin and one tooth
    head.add(ball(0.23, chitin, [0.01, -0.42, 0.22], [1.35, 0.85, 1]));
    const grin = (this.grin = new THREE.Group());
    grin.position.set(0.07, -0.425, 0.462);
    grin.rotation.set(0.18, 0.25, 0.22);
    grin.add(mesh(new THREE.CircleGeometry(0.15, 32, Math.PI, Math.PI), mouth));
    grin.add(mesh(new THREE.BoxGeometry(0.055, 0.055, 0.02), glint, [0.045, -0.027, 0.006]));
    head.add(grin);
  }

  // the DJ's own: a heavy brow and his headphones
  buildDj() {
    const brows = [-1, 1].map((s) => taperTube(brow(s), 0.052, 0.028, 20, 10));
    this.head.add(mesh(merge(brows.flatMap((g, i) => [g, ...hairy(g, 70, 0.055, 5 + i)])), this.materials.dark));
    this.materials.accent = new THREE.MeshStandardMaterial({ color: 0xff3b55, roughness: 0.35, metalness: 0.4, emissive: 0x6a0a18 });
    this.head.add(headphones(this.materials.accent));
  }

  // the MC's own: lashes, a microphone, ghost wings for the blur of speaking
  buildMc() {
    // lashes sweep up and out from the top outer side of each eye
    const lashes = [];
    for (const s of [-1, 1]) {
      for (const [x, y, z] of [[0.44, 0.83, 0.4], [0.64, 0.7, 0.36], [0.82, 0.52, 0.3]]) {
        const from = [s * 0.355 + s * x * 0.37, 0.08 + y * 0.43, 0.27 + z * 0.34];
        const mid = [from[0] + s * (x * 0.085 + 0.012), from[1] + y * 0.07, from[2] + z * 0.11];
        const tip = [mid[0] + s * (x * 0.07 + 0.045), mid[1] + y * 0.03 + 0.055, mid[2] + z * 0.04];
        lashes.push(taperTube([from, mid, tip], 0.022, 0.003, 8, 6));
      }
    }
    this.head.add(mesh(merge(lashes), this.materials.mouth));
    const steel = new THREE.MeshPhysicalMaterial({ color: 0xd8dcee, roughness: 0.22, metalness: 0.9, clearcoat: 1 });
    const grip = new THREE.MeshStandardMaterial({ color: 0x15131c, roughness: 0.4, metalness: 0.4 });
    this.mic = new THREE.Group();
    this.mic.add(mesh(new THREE.CylinderGeometry(0.075, 0.05, 0.42, 20), grip, [0, 0.12, 0]));
    this.mic.add(mesh(new THREE.TorusGeometry(0.1, 0.025, 10, 28).rotateX(Math.PI / 2), grip, [0, 0.36, 0]));
    this.mic.add(ball(0.135, steel, [0, 0.45, 0]));
    this.group.add(this.mic);
    const ghost = this.materials.wing.clone();
    ghost.opacity = 0.2;
    this.materials.ghost = ghost;
    this.ghosts = this.wings.flatMap(({ base, s }) => [-1, 1].map((k) => {
      const w = base.children[0].clone();
      w.material = ghost;
      w.visible = false;
      base.add(w);
      return { w, k, s };
    }));
  }

  // speaking: the mic comes to the mouth, the wings blur. The stage switches it with the bubble.
  talk(on) {
    this.talking = Boolean(on);
  }

  // a hand curls round what it holds; with nothing said it is as it was born
  grip(hand, on = hand.userData.rest) {
    hand.userData.open.visible = !on;
    hand.userData.fist.visible = Boolean(on);
  }

  // colours a skin may repaint; no argument gives the fly its own back
  tint(colours = {}) {
    const c = { ...this.base, ...colours };
    const { chitin, chest, dark, snout, belly } = this.materials;
    chitin.color.setHex(c.chitin);
    chest.color.setHex(c.chitin);
    dark.color.setHex(c.dark);
    this.materials.paw.color.setHex(c.dark);
    snout.color.setHex(c.snout);
    // the round abdomen has a painted texture of its own, which no colour is laid over
    belly.color.setHex(belly.map ? 0xffffff : c.belly);
    for (const m of [chitin, chest]) m.sheenColor.setHex(c.sheen);
  }

  // a skin's own materials in place of the fly's, by name, and whether it keeps the eyelids. With
  // nothing given the fly has its own back: they were never written to, so their gloss is as it was.
  dye(own = {}, lids = true) {
    const next = { ...this.materials, ...own };
    const swap = new Map(Object.keys(this.materials).map((name) => [this.dyed[name], next[name]]));
    this.group.traverse((o) => swap.has(o.material) && (o.material = swap.get(o.material)));
    this.dyed = next;
    for (const { lid } of this.lids) lid.visible = lids;
  }

  listen(dt, music) {
    this.sinceOnset += dt;
    if (music.playing && music.beat - this.lastBeat > 0.5) {
      const gap = this.sinceOnset;
      const per = gap > this.period * 1.6 ? gap / 2 : gap;
      if (per > 0.33 && per < 0.85) this.period = lerp(this.period, per, 0.2);
      this.correction = (Math.round(this.phase) - this.phase) * 0.45;
      this.sinceOnset = 0;
    }
    this.lastBeat = music.beat;
    const take = this.correction * Math.min(1, dt * 7);
    this.correction -= take;
    this.phase += dt / this.period + take;
  }

  update(dt, music) {
    const real = Number.isFinite(dt) ? clamp(dt, 0, 0.25) : 0; // the beat keeps real time
    dt = Math.min(real, 1 / 30); // springs and blends never take a long step
    this.time += real;
    this.listen(real, music);
    const t = this.time;
    const p = this.phase;
    const blend = 1 - Math.exp(-dt * 5);
    const wanted = music.playing ? clamp(0.7 + music.level * 0.5 + music.bass * 0.2, 0.7, 1.15) : 0;
    this.energy += (wanted - this.energy) * blend;

    // phrases of eight beats
    const phrase = ((Math.floor(p / 8) % 4) + 4) % 4;
    const beatIn = ((p % 8) + 8) % 8;
    const w = this.weights;
    const ease = (key, to) => (w[key] += (to - w[key]) * blend);
    ease("knob", phrase === 2 ? 1 : 0);
    ease("ear", phrase === 2 && beatIn < 6 ? 1 : 0);
    ease("both", phrase === 3 && beatIn < 4 ? 1 : 0);
    ease("idle", music.playing ? 0 : 1);
    ease("talk", this.talking ? 1 : 0);

    const E = this.energy;
    const live = 1 - w.idle;
    const down = ((Math.cos(TAU * p) + 1) / 2) ** 2; // 1 on the beat: the weight drops
    const nod = ((Math.cos(TAU * (p - 0.13)) + 1) / 2) ** 2; // the head follows late
    const sway = Math.sin(Math.PI * p);
    const slow = Math.sin((Math.PI * p) / 4);
    const breath = Math.sin(t * 2.1);

    this.body.position.set(sway * 0.13 * E, this.build.hip - down * 0.15 * E + breath * 0.012, 0);
    this.body.rotation.set(0, slow * 0.14 * live, -sway * 0.05 * E);
    this.torso.rotation.set(0.03 + down * 0.09 * E, slow * 0.08 * live, -sway * 0.07 * E);
    const squash = down * 0.05 * E + breath * 0.012;
    this.torso.scale.set(1 + squash * 0.5, 1 - squash * 0.4, 1 + squash * 0.5);
    const lag = this.bellySpring.step(this.body.position.y, dt) - this.body.position.y;
    this.abdomen.position.y = 0.16 + clamp(lag, -0.12, 0.12);
    this.abdomen.scale.set(1 - lag * 0.45 + breath * 0.01, 1 + lag * 0.55, 1 - lag * 0.45 + breath * 0.015);
    this.abdomen.rotation.z = sway * 0.06 * E;

    // head: nods to the beat; in silence it looks about, which is a fly's blink
    const look = Math.tanh(Math.sin(t * 0.9) * 4) * 0.34;
    const headBlend = 1 - Math.exp(-dt * 9);
    const h = this.head.rotation;
    h.x += (nod * 0.2 * E - 0.05 - h.x) * headBlend;
    h.y += (lerp(-0.26 - slow * 0.18, look, w.idle) - h.y) * headBlend;
    h.z += (lerp(Math.sin((Math.PI * p) / 2 + 0.6) * 0.13 * E - w.ear * 0.18, look * 0.4, w.idle) - h.z) * headBlend;

    // a wink at the end of every second phrase, lids heavy when nothing plays
    const wink = phrase % 2 === 1 && beatIn > 6 && beatIn < 7 ? Math.sin((beatIn - 6) * Math.PI) : 0;
    for (const { lid, s } of this.lids) {
      lid.rotation.x = lerp(-0.2 + down * 0.12 * E, 0.25, w.idle) + (s < 0 ? 0.3 : -0.08) + (s > 0 ? wink * 1.25 : 0);
      lid.rotation.z = s < 0 ? 0.2 : 0.02;
    }
    this.antennae.forEach((a, i) => {
      a.rotation.x = -nod * 0.25 * E + Math.sin(t * 3.3 + i * 2) * 0.08;
      a.rotation.z = Math.sin(t * 2.2 + i) * 0.07;
    });
    this.snout.rotation.x = nod * 0.22 * E - 0.05;
    this.snout.scale.z = 1 + down * 0.12 * E;

    const buzz = Math.sin(t * 46) * (0.04 + music.beat * 0.2 * live + w.talk * 0.28);
    if (this.mic) {
      this.grin.scale.y = 1 + w.talk * Math.abs(Math.sin(t * 11) * Math.sin(t * 4.3)) * 1.1;
      for (const g of this.ghosts) {
        g.w.visible = w.talk > 0.15;
        g.w.rotation.y = g.k * w.talk * (0.22 + 0.08 * Math.sin(t * 61));
        g.w.rotation.z = g.s * g.k * w.talk * 0.2;
      }
    }
    for (const { base, s } of this.wings) {
      base.rotation.set(0, s * (0.35 + buzz), s * (-0.08 + down * 0.16 * E + breath * 0.02 + buzz * 0.5));
    }

    this.body.updateMatrix();
    this.torso.updateMatrix();
    this.head.updateMatrix();
    this.moveLimbs(p, t, down);
  }

  // torso-space point -> fly space, into `out`
  fromTorso(out, x, y, z) {
    return out.set(x, y, z).applyMatrix4(this.torso.matrix).applyMatrix4(this.body.matrix);
  }

  moveLimbs(p, t, down) {
    const [target, pole, other] = this.v;
    const w = this.weights;
    const E = this.energy;
    const live = 1 - w.idle;
    for (let i = 0; i < 2; i++) {
      const s = i === 0 ? -1 : 1;
      const arm = this.arms[i];
      this.fromTorso(arm.root, s * this.build.shoulder, 0.82, 0.04);
      this.handTargets(s, p, t, down, target, pole);
      arm.solve(target, pole);
      const hand = i === 0 ? this.anchors.handR : this.anchors.handL;
      hand.position.copy(arm.end);
      // a hand on the deck lies forward, a raised one carries on from the forearm
      other.copy(arm.dir);
      if (arm.end.y < DECK.y + 0.25) other.lerp(tA.set(0, -0.15, 1), clamp((DECK.y + 0.25 - arm.end.y) * 5, 0, 1)).normalize();
      hand.quaternion.setFromUnitVectors(UP, other);
      if (s < 0 && this.mic) {
        // the microphone stands up in the fist, and leans to the mouth while speaking
        this.mouth(tA).sub(arm.end).normalize();
        other.set(-0.25, 1, 0.2).normalize().lerp(tA, w.talk).normalize();
        this.mic.position.copy(arm.end);
        this.mic.quaternion.setFromUnitVectors(UP, other);
        hand.quaternion.copy(this.mic.quaternion);
      }

      // middle legs: fists on the hips, elbows out
      const mid = this.mids[i];
      this.fromTorso(mid.root, s * this.build.midRoot, 0.45, 0.2);
      target.set(s * this.build.midHand, 0.2, 0.34).applyMatrix4(this.body.matrix);
      pole.set(s, 0.1, 0.2);
      mid.solve(target, pole);
      const midHand = i === 0 ? this.anchors.midR : this.anchors.midL;
      midHand.position.copy(mid.end);
      midHand.quaternion.setFromUnitVectors(UP, other.set(-s * 0.8, -0.4, 0.3).normalize());

      // hind legs: planted, the toe or heel tapping in turn
      const leg = this.legs[i];
      leg.root.set(s * this.build.hipX, 0.0, 0.0).applyMatrix4(this.body.matrix);
      const tap = Math.max(0, Math.sin(Math.PI * (p * 2 + i))) * (i === ((Math.floor(p / 16) % 2) + 2) % 2 ? 0.1 : 0) * E;
      target.set(s * this.build.foot, 0.13 + tap * 0.6, 0.12);
      pole.set(s * this.build.knee[0], this.build.knee[1], this.build.knee[2]);
      leg.solve(target, pole);
      const foot = i === 0 ? this.anchors.footR : this.anchors.footL;
      foot.position.copy(leg.end);
      foot.rotation.set(-tap * 2.5 * live, s * 0.3, 0);
      // the foot stays flat on the floor; the shin leans, and a boot's leg leans with it
      const ankle = i === 0 ? this.anchors.ankleR : this.anchors.ankleL;
      ankle.position.copy(leg.end);
      ankle.quaternion.setFromUnitVectors(UP, other.subVectors(leg.mid, leg.end).normalize());
    }
  }

  mouth(out) {
    out.set(0, -0.42, 0.56).applyMatrix4(this.head.matrix);
    return this.fromTorso(out, out.x, out.y, out.z);
  }

  // where hand s wants to be: every move is a weight, so one turns into the next without a jump
  handTargets(s, p, t, down, target, pole) {
    const w = this.weights;
    const E = this.energy;
    const [, , , a, b] = this.v;
    if (this.role === "mc") return this.mcTargets(s, p, t, down, target, pole);
    if (s < 0) {
      // right hand: scratches the record, or turns a knob
      const scratch = Math.sin(TAU * p * 2) * 0.14 + Math.sin(TAU * p) * 0.08;
      target.set(-DECK.x - scratch * 0.25, DECK.y + 0.08 + down * 0.02, DECK.z + scratch * E);
      a.set(-0.24 + Math.cos(TAU * p) * 0.035, DECK.y + 0.11, DECK.z - 0.02 + Math.sin(TAU * p) * 0.035);
      target.lerp(a, w.knob);
      b.set(-1.36 - down * 0.04, 2.82 - down * 0.4 * E, 0.42);
      target.lerp(b, w.both);
      pole.set(-1, -0.35, -0.1);
    } else {
      // left hand: up on the beat; to the ear for a phrase
      target.set(1.36 + Math.sin(Math.PI * p) * 0.14, 2.82 - down * 0.5 * E, 0.42 + down * 0.14);
      a.set(0.96, -0.08, 0.16).applyMatrix4(this.head.matrix); // on the cup of the headphones
      this.fromTorso(b, a.x, a.y, a.z);
      target.lerp(b, w.ear);
      pole.set(0.7, -0.8, 0.1);
    }
    if (w.idle > 0.001) {
      // cleaning the front legs before the face, then resting them on the table
      const rub = clamp(Math.sin(t * 0.8) * 3, 0, 1);
      const stroke = Math.sin(t * 13 + (s > 0 ? Math.PI : 0));
      a.set(s * 0.07, 1.98 + stroke * 0.09, 0.86 - stroke * 0.05);
      b.set(s * 0.42, DECK.y + 0.1, DECK.z - 0.06);
      target.lerp(b.lerp(a, rub), w.idle);
      pole.lerp(a.set(s, -0.7, 0), w.idle);
    }
  }

  // the MC: the right hand holds the microphone, the left one talks and calls the crowd
  mcTargets(s, p, t, down, target, pole) {
    const w = this.weights;
    const E = this.energy;
    const [, , , a, b] = this.v;
    if (s < 0) {
      target.set(-0.98 - down * 0.05, 1.45 - down * 0.14 * E, 0.68);
      this.mouth(a).add(b.set(-0.33, -0.52, 0.2));
      target.lerp(a, w.talk);
      pole.set(-1, -0.7, 0);
    } else {
      target.set(1.36 + Math.sin(Math.PI * p) * 0.16, 2.8 - down * 0.55 * E, 0.45 + down * 0.14);
      a.set(1.05 + Math.sin(Math.PI * p) * 0.3, 1.95 + down * 0.1, 1.05); // an open hand to the crowd
      target.lerp(a, w.knob);
      a.set(1.18 + Math.sin(t * 4.1) * 0.2, 2.15 + Math.sin(t * 6.3) * 0.22, 0.75 + Math.sin(t * 2.7) * 0.15);
      target.lerp(a, w.talk);
      target.lerp(a.set(0.82, 1.3, 0.35), w.idle * (1 - w.talk)); // silence: the fist on the hip
      pole.set(0.7, -0.8, 0.1);
    }
  }
}
