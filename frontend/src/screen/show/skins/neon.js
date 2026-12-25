// From aivis-one/DJMUXES@822ef83: show/skins/neon.js
// The neon flies: black gloss, pink for the DJ and cyan for the MC, glasses and wing rims that glow,
// and a light from behind so that black is seen on a dark wall. No glow pass: a tube in two soft shells.
import * as THREE from "three";
import { canvasTex, clamp } from "../fly/fly.js";
import { beard } from "./new-year.js";
import { finish, glasses, tube } from "./shades.js";

export const ACCENTS = { dj: 0xff2fb0, mc: 0x23e0ff };

// an edge of light on a body, in the fly's colour
function rimLit(material, colour) {
  const rim = { value: new THREE.Color(colour) };
  material.onBeforeCompile = (shader) => {
    shader.uniforms.rimColour = rim;
    shader.fragmentShader = `uniform vec3 rimColour;\n${shader.fragmentShader.replace("#include <emissivemap_fragment>", `#include <emissivemap_fragment>
      totalEmissiveRadiance += rimColour * 1.1 * pow(1.0 - saturate(abs(dot(normal, normalize(vViewPosition)))), 2.5);`)}`;
  };
  material.customProgramCacheKey = () => "rim";
  return material;
}

function materials(fly, accent) {
  const own = fly.materials;
  const black = (base) => rimLit(finish(base, { map: null, vertexColors: false, color: 0x07070c, roughness: 0.2, metalness: 0.35, clearcoat: 1, clearcoatRoughness: 0.08, sheen: 0 }), accent);
  const wing = finish(own.wing, { color: accent, emissive: accent, emissiveMap: own.wing.map, emissiveIntensity: 0.7, opacity: 0.45, iridescence: 0 });
  const eye = finish(own.eye, { map: null, emissiveMap: null, color: 0x14060f, roughness: 0.1, emissive: new THREE.Color(accent).multiplyScalar(0.18) });
  const phones = own.accent && { accent: new THREE.MeshBasicMaterial({ color: accent, toneMapped: false }) };
  return { ...phones, paw: black(own.paw), chitin: black(own.chitin), chest: black(own.chest), dark: black(own.dark), belly: black(own.belly), snout: black(own.snout), eye, wing, ghost: finish(wing, { opacity: 0.15 }) };
}

// a glowing line: the core and two soft shells round it
function neonLine(colour) {
  const core = new THREE.MeshBasicMaterial({ color: new THREE.Color(colour).lerp(new THREE.Color(0xffffff), 0.25), toneMapped: false });
  const shells = [[2.6, 0.22], [5, 0.08]].map(([wide, opacity]) => [wide, new THREE.MeshBasicMaterial({ color: colour, toneMapped: false, transparent: true, opacity, blending: THREE.AdditiveBlending, depthWrite: false })]);
  return (points, radius, closed, segments) => {
    const line = new THREE.Group();
    line.add(tube(points, radius, closed, segments, core, 6));
    for (const [wide, material] of shells) line.add(tube(points, radius * wide, closed, segments, material, 8));
    return line;
  };
}

function halo(colour) {
  const map = canvasTex(256, 256, (x) => {
    const g = x.createRadialGradient(128, 128, 0, 128, 128, 128);
    g.addColorStop(0, "rgba(255,255,255,0.8)");
    g.addColorStop(0.55, "rgba(255,255,255,0.3)");
    g.addColorStop(1, "rgba(255,255,255,0)");
    x.fillStyle = g;
    x.fillRect(0, 0, 256, 256);
  });
  const glow = new THREE.Mesh(new THREE.PlaneGeometry(3.6, 4.6), new THREE.MeshBasicMaterial({ map, color: colour, transparent: true, opacity: 0.45, depthWrite: false, blending: THREE.AdditiveBlending }));
  glow.position.set(0, 2.0, -1.5);
  return glow;
}

export default {
  dress(fly) {
    const accent = ACCENTS[fly.role] ?? ACCENTS.dj;
    const own = materials(fly, accent);
    const line = neonLine(accent);
    const lens = new THREE.MeshPhysicalMaterial({ color: 0x020204, roughness: 0.04, metalness: 0.2, clearcoat: 1, transparent: true, opacity: 0.55, side: THREE.DoubleSide, depthWrite: false });
    const shades = glasses(lens, line);
    const b = beard({ fur: own.dark });
    fly.anchors.head.add(shades, b.root, b.moustache);
    const rim = fly.wingOutline.map(([x, y]) => new THREE.Vector3(x, y, 0));
    const wings = fly.wings.map(({ base }) => {
      const edge = line(rim, 0.02, true, 72);
      base.children[0].add(edge);
      return edge;
    });
    const back = halo(accent);
    fly.group.add(back);
    return {
      objects: [shades, b.root, b.moustache, ...wings, back],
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
