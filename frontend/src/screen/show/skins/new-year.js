// From aivis-one/DJMUXES@822ef83: show/skins/new-year.js
// The New Year flies: Father Frost's hat, beard and brows, mittens, felt boots, colours; the Snow Maiden.
import * as THREE from "three";
import { Spring, ball, brow, clamp, merge, mesh, taperTube } from "../fly/fly.js";
import { finish } from "./shades.js";

const materials = () => ({
  velvet: new THREE.MeshPhysicalMaterial({ color: 0xc50f24, roughness: 0.62, sheen: 1, sheenColor: 0xff6a6a, sheenRoughness: 0.35 }),
  fur: new THREE.MeshPhysicalMaterial({ color: 0xfdfaf4, roughness: 0.92, sheen: 1, sheenColor: 0xffffff, sheenRoughness: 0.6, emissive: 0x2a2a30 }),
});

// lumpy like fur; equal points move equally, so seams stay closed
function fluff(geometry, amount) {
  const p = geometry.attributes.position;
  const n = geometry.attributes.normal;
  for (let i = 0; i < p.count; i++) {
    const x = p.getX(i), y = p.getY(i), z = p.getZ(i);
    const d = (Math.sin(x * 47 + y * 19) * Math.sin(y * 43 + z * 23) * Math.sin(z * 41 + x * 17)) * amount;
    p.setXYZ(i, x + n.getX(i) * d, y + n.getY(i) * d, z + n.getZ(i) * d);
  }
  geometry.computeVertexNormals();
  return geometry;
}
const pompom = (r, fur) => mesh(fluff(new THREE.SphereGeometry(r, 48, 32), r * 0.11), fur);
const band = (r, thickness, fur) => {
  const m = mesh(fluff(new THREE.TorusGeometry(r, thickness, 20, 120), thickness * 0.3), fur);
  m.rotation.x = Math.PI / 2;
  return m;
};

function hat({ velvet, fur }) {
  const root = new THREE.Group();
  root.position.set(0, 0.45, -0.06);
  root.rotation.set(-0.2, 0, 0.1);
  root.add(mesh(taperTube([[0, -0.08, 0], [0, 0.2, -0.03], [-0.07, 0.45, -0.06], [-0.22, 0.6, -0.06]], 0.45, 0.19, 24, 32), velvet));
  const trim = band(0.45, 0.105, fur);
  trim.position.y = 0.02;
  root.add(trim);
  const flop = new THREE.Group(); // the soft end, swinging
  flop.position.set(-0.22, 0.6, -0.06);
  flop.add(ball(0.19, velvet));
  flop.add(mesh(taperTube([[0, 0, 0], [-0.22, 0.07, 0], [-0.45, -0.06, 0.02], [-0.56, -0.32, 0.05]], 0.19, 0.06, 24, 24), velvet));
  const bob = new THREE.Group();
  bob.position.set(-0.56, -0.32, 0.05);
  const puff = pompom(0.17, fur);
  puff.position.y = -0.11;
  bob.add(puff);
  flop.add(bob);
  root.add(flop);
  return { root, flop, bob };
}

// one soft mass with combed waves and a scalloped hem, not a bunch of separate strings
function beardMass() {
  const g = new THREE.SphereGeometry(1, 96, 72);
  const p = g.attributes.position;
  for (let i = 0; i < p.count; i++) {
    const x = p.getX(i), y = p.getY(i), z = p.getZ(i);
    const down = (1 - y) / 2; // 0 at the lips, 1 at the hem
    const around = Math.atan2(x, z);
    const comb = 1 + 0.075 * Math.sin(around * 17 + Math.sin(down * 11) * 1.6) * Math.min(1, down * 2.5);
    const scallop = 1 + 0.13 * Math.abs(Math.sin(around * 5)) * Math.max(0, down - 0.45);
    const wide = 0.45 * (1 - 0.55 * down ** 2.2) * comb;
    p.setXYZ(i, x * wide * 1.12, -down * 0.74 * scallop, z * 0.21 * comb - x * x * 0.2 + Math.sin(down * Math.PI) * 0.06);
  }
  g.computeVertexNormals();
  return g;
}

export function beard({ fur }) {
  const root = new THREE.Group();
  root.position.set(0, -0.3, 0.33);
  const lock = (points, r, parent = root) => parent.add(mesh(fluff(taperTube(points, r, 0.012, 24, 12), 0.01), fur));
  root.add(mesh(beardMass(), fur));
  // side whiskers up the cheeks
  for (const s of [-1, 1]) {
    root.add(mesh(fluff(taperTube([[s * 0.5, 0.25, -0.14], [s * 0.5, 0.04, -0.03], [s * 0.36, -0.14, 0.05]], 0.06, 0.13, 20, 14), 0.016), fur));
  }
  // a few curls at the hem
  for (const s of [-1, 1]) {
    lock([[s * 0.2, -0.45, 0.14], [s * 0.3, -0.64, 0.14], [s * 0.42, -0.66, 0.1], [s * 0.42, -0.56, 0.1]], 0.085);
  }
  lock([[0, -0.55, 0.16], [0.02, -0.76, 0.18], [0.11, -0.86, 0.16], [0.16, -0.77, 0.16]], 0.1);
  // moustache: two fat curled wings round the nose
  const moustache = new THREE.Group();
  moustache.position.set(0, -0.3, 0.55);
  for (const s of [-1, 1]) {
    lock([[s * 0.01, 0.0, 0.06], [s * 0.19, -0.1, 0.07], [s * 0.38, -0.07, -0.01], [s * 0.5, 0.05, -0.08], [s * 0.47, 0.13, -0.09]], 0.115, moustache);
  }
  return { root, moustache };
}

function mitten({ velvet, fur }) {
  const g = new THREE.Group();
  g.add(ball(0.16, velvet, [0, 0.13, 0], [1.05, 1.25, 0.85]));
  g.add(ball(0.07, velvet, [0.14, 0.09, 0.05], [1, 1.45, 1]));
  const cuff = band(0.1, 0.055, fur);
  cuff.position.y = -0.02;
  g.add(cuff);
  return g;
}

// A felt boot in two parts: the foot, on the fly's foot, and the leg with its fur rim, on the end of the
// shin. In one part it stood upright while the shin leaned out of its rim.
function boot({ velvet, fur }, side) {
  const foot = new THREE.Group(), leg = new THREE.Group();
  foot.add(ball(0.17, velvet, [0, -0.01, 0.1], [1.05, 0.74, 1.6]));
  foot.rotation.z = side * -0.03;
  leg.add(mesh(new THREE.CylinderGeometry(0.125, 0.135, 0.22, 24), velvet, [0, 0.06, 0]));
  const top = band(0.13, 0.06, fur);
  top.position.y = 0.18;
  leg.add(top);
  return { foot, leg };
}

// the two boots on a fly, as large as asked
function boots(wear, materials, size) {
  for (const [end, side] of [["R", -1], ["L", 1]]) {
    const { foot, leg } = boot(materials, side);
    wear("foot" + end, sized(foot, size));
    wear("ankle" + end, sized(leg, size));
  }
}

// a six-armed silver snowflake, flat, facing +z
function snowflake(size, silver) {
  const g = new THREE.Group();
  const arm = new THREE.BoxGeometry(size * 2, size * 0.17, size * 0.14);
  const twig = new THREE.BoxGeometry(size * 0.55, size * 0.13, size * 0.12);
  for (let i = 0; i < 3; i++) {
    const m = mesh(arm, silver);
    m.rotation.z = (i * Math.PI) / 3;
    g.add(m);
  }
  for (let i = 0; i < 6; i++) {
    const a = (i * Math.PI) / 3;
    for (const k of [-1, 1]) {
      const m = mesh(twig, silver, [Math.cos(a) * size * 0.62 - Math.sin(a) * k * size * 0.17, Math.sin(a) * size * 0.62 + Math.cos(a) * k * size * 0.17, 0]);
      m.rotation.z = a + k * 0.8;
      g.add(m);
    }
  }
  return g;
}

// the crescent headdress: blue velvet, a silver edge with pearls
function kokoshnik(velvet, silver, pearl) {
  const g = new THREE.Group();
  const edge = [[-0.74, -0.08], [-0.66, 0.34], [-0.34, 0.62], [0, 0.82], [0.34, 0.62], [0.66, 0.34], [0.74, -0.08]];
  const curve = new THREE.SplineCurve(edge.map(([x, y]) => new THREE.Vector2(x, y)));
  const shape = new THREE.Shape(curve.getPoints(60));
  shape.quadraticCurveTo(0, 0.38, -0.74, -0.08);
  g.add(mesh(new THREE.ExtrudeGeometry(shape, { depth: 0.07, bevelThickness: 0.02, bevelSize: 0.02 }), velvet, [0, 0, -0.035]));
  g.add(mesh(taperTube(edge.map(([x, y]) => [x, y, 0.035]), 0.045, 0.045, 64, 10), silver));
  for (let i = 1; i < 12; i++) {
    const at = curve.getPoint(i / 12);
    g.add(ball(0.04, pearl, [at.x * 0.86, at.y * 0.86, 0.065]));
  }
  const flake = snowflake(0.15, silver);
  flake.position.set(0, 0.5, 0.075);
  g.add(flake);
  return g;
}

// a long fair plait with a blue ribbon at its end
function braid(hair, velvet) {
  const g = new THREE.Group();
  const path = new THREE.CatmullRomCurve3([[0, 0, 0], [0.2, -0.3, 0.2], [0.14, -0.72, 0.5], [0.02, -1.12, 0.6], [-0.02, -1.45, 0.58]].map((v) => new THREE.Vector3(...v)));
  const links = 15;
  for (let i = 0; i < links; i++) {
    const at = path.getPointAt(i / links);
    const r = 0.135 - 0.055 * (i / links);
    const k = i % 2 ? 1 : -1;
    const knot = ball(r, hair, [at.x + k * r * 0.34, at.y, at.z], [0.82, 1.28, 0.82]);
    knot.rotation.z = k * 0.62;
    g.add(knot);
  }
  const end = path.getPointAt(1);
  for (const s of [-1, 1]) {
    const bow = mesh(new THREE.TorusGeometry(0.075, 0.03, 10, 24), velvet, [end.x + s * 0.09, end.y + 0.02, end.z]);
    bow.scale.y = 0.65;
    bow.rotation.z = s * -0.5;
    g.add(bow);
  }
  g.add(ball(0.045, velvet, [end.x, end.y + 0.02, end.z]));
  g.add(mesh(taperTube([[end.x, end.y, end.z], [end.x + 0.02, end.y - 0.14, end.z], [end.x - 0.01, end.y - 0.27, end.z]], 0.07, 0.006, 12, 10), hair));
  return g;
}

// The MC is the Snow Maiden beside the DJ's Father Frost: a pale blue fur-trimmed coat with silver
// snowflakes, a kokoshnik and a long fair plait; the lashes are the fly's own (fly.js).
// Her coat: closed to below the belly, or cut at the waist, so that the abdomen is seen under it.
function maiden(fly, open) {
  const velvet = new THREE.MeshPhysicalMaterial({ color: 0x2f7fe8, roughness: 0.5, sheen: 1, sheenColor: 0xbfe4ff, sheenRoughness: 0.3 });
  const ice = new THREE.MeshPhysicalMaterial({ color: 0x8fcdf6, roughness: 0.55, sheen: 1, sheenColor: 0xffffff, sheenRoughness: 0.35, side: THREE.DoubleSide });
  const silver = new THREE.MeshPhysicalMaterial({ color: 0xf2f6ff, roughness: 0.18, metalness: 0.8, emissive: 0x39425c });
  const pearl = new THREE.MeshPhysicalMaterial({ color: 0xffffff, roughness: 0.15, clearcoat: 1, emissive: 0x333844 });
  const hair = new THREE.MeshPhysicalMaterial({ color: 0xf2c866, roughness: 0.42, sheen: 1, sheenColor: 0xfff0b0, emissive: 0x3a2a08 });
  const { fur } = materials();
  const objects = [];
  const wear = (anchor, part) => {
    fly.anchors[anchor].add(part);
    objects.push(part);
    return part;
  };

  const crown = new THREE.Group();
  crown.position.set(0, 0.44, -0.02);
  crown.rotation.x = -0.14;
  crown.add(kokoshnik(velvet, silver, pearl));
  const trim = band(0.43, 0.075, fur);
  trim.position.y = -0.04;
  crown.add(trim);
  wear("head", crown);

  const plait = new THREE.Group();
  plait.position.set(0.6, 0.02, -0.04);
  plait.add(braid(hair, velvet));
  wear("head", plait);

  // the short coat: a bell from the collar to below the belly
  const coat = new THREE.Group();
  const closed = [[0.7, -0.14], [0.64, 0.08], [0.55, 0.3], [0.46, 0.48], [0.52, 0.66], [0.49, 0.84], [0.36, 0.99], [0.27, 1.05]];
  // the short jacket flares from the waist like a little skirt of its own, above the abdomen
  const profile = open ? [[0.6, 0.34], [0.5, 0.43], [0.44, 0.52], [0.5, 0.68], [0.47, 0.84], [0.35, 0.99], [0.27, 1.05]] : closed;
  const [hemRadius, hemY] = profile[0];
  const cloth = mesh(new THREE.LatheGeometry(profile.map(([r, y]) => new THREE.Vector2(r, y)), 56), ice);
  cloth.scale.z = 0.94;
  coat.add(cloth);
  const collar = band(0.34, 0.095, fur);
  collar.position.y = 1.03;
  const hem = band(hemRadius, open ? 0.07 : 0.095, fur);
  hem.position.y = hemY;
  hem.scale.y = 0.94;
  const belt = mesh(new THREE.TorusGeometry(open ? 0.455 : 0.47, 0.035, 12, 64), silver, [0, open ? 0.52 : 0.48, 0], [1, 0.94, 1]);
  belt.rotation.x = Math.PI / 2;
  const front = open ? [[0, 1.0, 0.33], [0, 0.82, 0.46], [0, 0.66, 0.48], [0, 0.52, 0.43], [0, 0.43, 0.48], [0, 0.35, 0.56]]
    : [[0, 1.0, 0.33], [0, 0.82, 0.47], [0, 0.66, 0.5], [0, 0.48, 0.45], [0, 0.3, 0.53], [0, 0.08, 0.61], [0, -0.12, 0.67]];
  const placket = mesh(taperTube(front, 0.05, 0.05, 40, 10), fur);
  coat.add(collar, hem, belt, placket);
  const flakes = open ? [[-0.3, 0.45, 0.065], [0.3, 0.6, 0.08], [-0.24, 0.72, 0.075]]
    : [[-0.3, 0.12, 0.11], [0.32, 0.24, 0.085], [0.24, -0.02, 0.06], [-0.24, 0.72, 0.075], [0.52, 0.02, 0.09], [-0.5, 0.26, 0.07]];
  for (const [x, y, size] of flakes) {
    const flake = snowflake(size, silver);
    // lay it on the cloth: find the radius at this height
    const i = Math.max(1, profile.findIndex(([, py]) => py >= y));
    const [r0, y0] = profile[i - 1], [r1, y1] = profile[i];
    const r = r0 + ((r1 - r0) * (y - y0)) / (y1 - y0) + 0.025;
    const z = Math.sqrt(Math.max(0, r * r - x * x));
    flake.position.set(x, y, z * 0.94);
    flake.rotation.y = Math.atan2(x, z);
    coat.add(flake);
  }
  wear("torso", coat);

  const m = { velvet: ice, fur };
  for (const anchor of ["handR", "handL", "midR", "midL"]) wear(anchor, sized(mitten(m), 0.86));
  boots(wear, { velvet, fur }, 0.86);
  const b = beard({ fur });
  fly.anchors.head.add(b.root, b.moustache);
  objects.push(b.root, b.moustache);

  const swing = new Spring(45, 3.5);
  let started = false;
  return {
    objects,
    // the real abdomen is wider than the coat's waist: under the coat it is not drawn
    // the mittens and boots cover the ends of the legs
    // an open coat shows it, and there it is gold and not brown: metal, and no dark bands as on a bee
    materials: { paw: covered(), belly: open ? finish(fly.materials.belly, { vertexColors: false, color: 0xffc030, metalness: 0.45, roughness: 0.26, sheen: 0, emissive: 0x6a4200 }) : covered() },
    setBeard(on) {
      b.root.visible = b.moustache.visible = on;
    },
    update(dt) {
      dt = clamp(dt, 0, 1 / 30);
      const side = fly.body.position.x + fly.head.rotation.z * -0.6;
      if (!started) swing.x = side;
      started = true;
      plait.rotation.z = clamp((swing.step(side, dt) - side) * -2.2, -0.3, 0.3) - fly.head.rotation.z * 0.6;
      plait.rotation.x = -fly.head.rotation.x * 0.8;
      b.root.rotation.x = -fly.head.rotation.x * 0.7;
    },
  };
}

const covered = () => new THREE.MeshBasicMaterial({ visible: false });
const sized = (part, size) => {
  part.scale.setScalar(size);
  return part;
};

// THE COLOUR SETS, one table: A the DJ grey-blue and the MC emerald with a golden abdomen; B her blue-green,
// nearer to her coat; C both a house fly's grey in warm light; D is A with her coat open over the abdomen.
const BLUE = { chitin: 0x55699c, dark: 0x6276ac, belly: 0x506aa4, snout: 0xc86a68, sheen: 0x5f9bff };
const GOLDEN = 0xf0ae2c;
export const SETS = {
  A: { dj: BLUE, mc: { chitin: 0x12a56e, dark: 0x18a474, belly: GOLDEN, snout: 0xe8707e, sheen: 0xa8ffd8 }, open: false },
  B: { dj: BLUE, mc: { chitin: 0x249fd0, dark: 0x2a90bc, belly: GOLDEN, snout: 0xe8707e, sheen: 0xb0ecff }, open: false },
  C: {
    dj: { chitin: 0x7a7268, dark: 0x6a5e52, belly: 0xd09a3a, snout: 0xcc7462, sheen: 0xffc078 },
    mc: { chitin: 0x968b7e, dark: 0x7a6c5e, belly: 0xf0b848, snout: 0xe8807a, sheen: 0xffd9a0 },
    open: false,
  },
};
SETS.D = { ...SETS.A, open: true };
// THE SWITCH: the set the show wears, chosen by the owner
export const COLOUR_SET = "D";

export const newYear = (name) => ({
  colours: SETS[name].dj,
  mcColours: SETS[name].mc,
  beard: { dj: true },
  dress(fly) {
    if (fly.role === "mc") return maiden(fly, SETS[name].open);
    const m = materials();
    const h = hat(m);
    const b = beard(m);
    // Father Frost's white brows over the fly's own
    const brows = mesh(merge([-1, 1].map((s) => fluff(taperTube(brow(s).map(([x, y, z]) => [x, y + 0.02, z + 0.04]), 0.09, 0.048, 24, 14), 0.014))), m.fur);
    fly.anchors.head.add(h.root, b.root, b.moustache, brows);
    const objects = [h.root, b.root, b.moustache, brows];
    const wear = (anchor, part) => {
      fly.anchors[anchor].add(part);
      objects.push(part);
    };
    for (const anchor of ["handR", "handL", "midR", "midL"]) wear(anchor, sized(mitten(m), 1.08));
    boots(wear, m, 1.08);

    const swingZ = new Spring(70, 5), swingX = new Spring(70, 5), pendulum = new Spring(40, 2.6), chin = new Spring(90, 8);
    let started = false;
    return {
      objects,
      materials: { paw: covered() },
      setBeard(on) {
        b.root.visible = b.moustache.visible = on;
      },
      update(dt) {
        dt = clamp(dt, 0, 1 / 30);
        // how far the head has gone sideways and down: what hangs from it lags behind
        const side = fly.body.position.x + fly.head.rotation.z * -0.6;
        const height = fly.body.position.y - fly.head.rotation.x * 0.3;
        if (!started) {
          swingZ.x = side;
          swingX.x = height;
          pendulum.x = side;
          chin.x = height;
          started = true;
        }
        h.flop.rotation.z = clamp((swingZ.step(side, dt) - side) * -3 + (swingX.step(height, dt) - height) * 3.5, -0.6, 0.6);
        h.bob.rotation.z = clamp((pendulum.step(side, dt) - side) * -6, -1, 1) - h.flop.rotation.z * 0.6;
        h.bob.rotation.x = clamp(swingX.v * 0.5, -0.5, 0.5);
        const lift = clamp(chin.step(height, dt) - height, -0.12, 0.12);
        b.root.rotation.x = -fly.head.rotation.x * 0.7 - Math.abs(lift) * 1.6;
        b.root.scale.y = 1 + lift * 0.9;
        b.root.rotation.z = -fly.head.rotation.z * 0.5;
      },
    };
  },
});
export default newYear(COLOUR_SET);
