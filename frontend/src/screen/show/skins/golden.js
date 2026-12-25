// From aivis-one/DJMUXES@822ef83: show/skins/golden.js
// The golden flies: gold all over, dark glasses in gold rims, a chain on the DJ, a sequin dress on the MC.
import * as THREE from "three";
import { clamp, mesh } from "../fly/fly.js";
import { beard } from "./new-year.js";
import { finish, glasses, tube } from "./shades.js";

const GOLD = 0xffc54a;
const DRESS = [0x8c0f3c, 0xb0164e, 0x6d0a30, 0xd9396a, 0xffc9d8];

function materials(fly) {
  const own = fly.materials;
  // the faint glow of its own keeps gold from turning brown where the room it reflects is dark
  const gold = (base, color) => finish(base, { map: null, vertexColors: false, color, metalness: 1, roughness: 0.25, sheen: 0, emissive: 0x2a1a04 });
  const eye = finish(own.eye, { map: null, emissiveMap: null, color: 0x3a1204, metalness: 0.4, roughness: 0.12, emissive: 0x000000 });
  const wing = finish(own.wing, { color: 0xffd27a, emissive: 0x6a4a10, opacity: 0.6, metalness: 0.5, iridescence: 0 });
  return {
    ...(own.accent && { accent: gold(own.accent, 0xfff0c0) }),
    chitin: gold(own.chitin, GOLD), chest: gold(own.chest, GOLD), dark: gold(own.dark, 0xd99c2b), paw: gold(own.paw, 0xd99c2b), snout: gold(own.snout, GOLD),
    // the abdomen keeps the darker lips of its plates, or the rings are lost in the shine
    belly: finish(gold(own.belly, 0xffd060), { vertexColors: own.belly.vertexColors, emissive: 0x3a2606, roughness: 0.3 }),
    eye, wing, ghost: finish(wing, { opacity: 0.2 }),
  };
}

// links of a chain along a curve, turned in turn, and a medal at its lowest
function chain(points, link, material) {
  const curve = new THREE.CatmullRomCurve3(points.map((p) => new THREE.Vector3(...p)));
  const count = Math.round(curve.getLength() / (link * 1.35));
  const links = new THREE.InstancedMesh(new THREE.TorusGeometry(link, link * 0.32, 8, 14), material, count);
  const o = new THREE.Object3D(), along = new THREE.Vector3(1, 0, 0);
  for (let i = 0; i < count; i++) {
    const t = (i + 0.5) / count;
    o.position.copy(curve.getPointAt(t));
    o.quaternion.setFromUnitVectors(along, curve.getTangentAt(t));
    o.rotateX(i % 2 ? Math.PI / 2 : 0.25);
    o.updateMatrix();
    links.setMatrixAt(i, o.matrix);
  }
  links.castShadow = true;
  const low = curve.getPointAt(0.5);
  // the medal: a domed disc in a raised rim, so that it catches light as metal does
  const medal = new THREE.Group();
  medal.position.set(low.x, low.y - link * 4, low.z);
  // a pale face in the gold rim: gold on the gold abdomen read as an empty ring
  const face = material.clone();
  face.color.setHex(0xfff4d0);
  face.emissive.setHex(0x6a5520);
  medal.add(mesh(new THREE.SphereGeometry(link * 3, 28, 12).scale(1, 1, 0.3), face), mesh(new THREE.TorusGeometry(link * 2.8, link * 0.45, 8, 32), material));
  const g = new THREE.Group();
  g.add(links, medal);
  return g;
}

// how far forward the belly comes where a medal of this size lies on it, at a height in the body's space
function front(fly, y, size) {
  const p = fly.belly.geometry.attributes.position, at = new THREE.Vector3();
  fly.belly.updateMatrix();
  let far = 0;
  for (let i = 0; i < p.count; i++) {
    at.fromBufferAttribute(p, i).applyMatrix4(fly.belly.matrix);
    if (Math.abs(at.x) < size && Math.abs(fly.abdomen.position.y + at.y - y) < size) far = Math.max(far, at.z);
  }
  return fly.abdomen.position.z + far;
}

// sequins strewn over a body, each tilted a little its own way
function sequins(body, count, size) {
  body.updateMatrix();
  const shape = (body.geometry.index ? body.geometry.toNonIndexed() : body.geometry.clone()).applyMatrix4(body.matrix);
  const p = shape.attributes.position;
  const triangle = new THREE.Triangle(), a = new THREE.Vector3(), b = new THREE.Vector3(), c = new THREE.Vector3();
  const faces = [];
  let total = 0;
  for (let i = 0; i < p.count; i += 3) {
    triangle.set(a.fromBufferAttribute(p, i), b.fromBufferAttribute(p, i + 1), c.fromBufferAttribute(p, i + 2));
    total += triangle.getArea();
    faces.push([i, total]);
  }
  let seed = 7;
  const random = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  const dress = new THREE.InstancedMesh(new THREE.CircleGeometry(size, 7), new THREE.MeshStandardMaterial({ metalness: 1, roughness: 0.22, emissive: 0x2a0410, side: THREE.DoubleSide }), count);
  const o = new THREE.Object3D(), colour = new THREE.Color(), normal = new THREE.Vector3();
  for (let k = 0; k < count; k++) {
    const at = random() * total;
    let low = 0, high = faces.length - 1;
    while (low < high) {
      const middle = (low + high) >> 1;
      if (faces[middle][1] < at) low = middle + 1;
      else high = middle;
    }
    const i = faces[low][0];
    let u = random(), v = random();
    if (u + v > 1) [u, v] = [1 - u, 1 - v];
    a.fromBufferAttribute(p, i);
    b.fromBufferAttribute(p, i + 1).sub(a);
    c.fromBufferAttribute(p, i + 2).sub(a);
    normal.crossVectors(b, c).normalize();
    o.position.copy(a).addScaledVector(b, u).addScaledVector(c, v).addScaledVector(normal, size * 0.4);
    normal.x += (random() - 0.5) * 0.7;
    normal.y += (random() - 0.5) * 0.7;
    normal.z += (random() - 0.5) * 0.7;
    o.lookAt(normal.normalize().add(o.position));
    o.updateMatrix();
    dress.setMatrixAt(k, o.matrix);
    dress.setColorAt(k, colour.setHex(DRESS[Math.floor(random() * DRESS.length)]));
  }
  shape.dispose();
  dress.castShadow = true;
  return dress;
}

// a short flared dress from the chest to a wide hem, sewn all over with sequins
function gown() {
  // room for either belly; short and narrow enough that her knees stay clear of the hem as she dances
  const profile = [[0.66, -0.22], [0.62, -0.08], [0.57, 0.08], [0.52, 0.22], [0.45, 0.36], [0.39, 0.48], [0.39, 0.6], [0.37, 0.72]];
  const cloth = mesh(new THREE.LatheGeometry(profile.map(([r, y]) => new THREE.Vector2(r, y)), 48), new THREE.MeshStandardMaterial({ color: 0x7a0c34, metalness: 0.6, roughness: 0.4, emissive: 0x200308, side: THREE.DoubleSide }));
  const g = new THREE.Group();
  g.add(cloth, sequins(cloth, 1400, 0.032));
  return g;
}

export default {
  dress(fly) {
    const own = materials(fly);
    const metal = new THREE.MeshStandardMaterial({ color: 0xffd070, metalness: 1, roughness: 0.2, emissive: 0x2a1a04 });
    const lens = new THREE.MeshPhysicalMaterial({ color: 0x020204, roughness: 0.04, metalness: 0.2, clearcoat: 1, side: THREE.DoubleSide });
    const shades = glasses(lens, (points, radius, closed, segments) => tube(points, radius, closed, segments, metal));
    const b = beard({ fur: own.chitin });
    fly.anchors.head.add(shades, b.root, b.moustache);
    let worn;
    if (fly.role === "mc") {
      worn = gown();
      fly.torso.add(worn);
    } else {
      // the chain's lowest point and the medal under it, just clear of the belly
      const link = 0.038, low = front(fly, 0.42 - link * 4, link * 3) + link * 1.2;
      const [wide, , deep] = fly.build.chest;
      worn = chain([[-0.37 * wide, 1.0, 0.29 * deep], [-0.25 * wide, 0.64, 0.44 * deep], [0, 0.42, low], [0.25 * wide, 0.64, 0.44 * deep], [0.37 * wide, 1.0, 0.29 * deep]], link, metal);
      fly.torso.add(worn);
    }
    return {
      objects: [shades, b.root, b.moustache, worn],
      materials: own,
      lids: false,
      setBeard(on) {
        b.root.visible = b.moustache.visible = on;
      },
      update() {
        b.root.rotation.x = clamp(-fly.head.rotation.x * 0.7, -0.3, 0.3);
      },
    };
  },
};
