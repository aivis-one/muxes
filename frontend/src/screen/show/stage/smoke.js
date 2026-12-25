// From aivis-one/DJMUXES@822ef83: show/stage/smoke.js
// Low smoke over the floor: one draw call of soft billboards. The shader lets none of it rise above
// SMOKE_TOP, so the flies' faces and everything written stay clear.
import * as THREE from "three";
import { canvasTex } from "../fly/fly.js";

export const SMOKE_PUFFS = 36;
export const SMOKE_TOP = 1.5;

const cloud = () => canvasTex(128, 128, (x) => {
  let seed = 7;
  const next = () => ((seed = (seed * 48271) % 2147483647) / 2147483647);
  for (let i = 0; i < 60; i++) {
    const a = next() * Math.PI * 2, d = next() * 36, r = 10 + next() * 18;
    const cx = 64 + Math.cos(a) * d, cy = 64 + Math.sin(a) * d;
    const g = x.createRadialGradient(cx, cy, 0, cx, cy, r);
    g.addColorStop(0, "rgba(255,255,255,0.16)");
    g.addColorStop(1, "rgba(255,255,255,0)");
    x.fillStyle = g;
    x.fillRect(0, 0, 128, 128);
  }
});

export function createSmoke(scene) {
  const quad = new THREE.PlaneGeometry(1, 1);
  const geometry = new THREE.InstancedBufferGeometry();
  geometry.index = quad.index;
  geometry.setAttribute("position", quad.attributes.position);
  geometry.setAttribute("uv", quad.attributes.uv);
  const places = new Float32Array(SMOKE_PUFFS * 4); // x, y, z, width
  const colours = new Float32Array(SMOKE_PUFFS * 3);
  const place = new THREE.InstancedBufferAttribute(places, 4).setUsage(THREE.DynamicDrawUsage);
  const colour = new THREE.InstancedBufferAttribute(colours, 3).setUsage(THREE.DynamicDrawUsage);
  geometry.setAttribute("place", place);
  geometry.setAttribute("tone", colour);
  geometry.instanceCount = SMOKE_PUFFS;
  const material = new THREE.ShaderMaterial({
    uniforms: { map: { value: cloud() }, density: { value: 0 } },
    transparent: true,
    depthWrite: false,
    vertexShader: `attribute vec4 place; attribute vec3 tone; varying vec2 vUv; varying vec3 vTone; varying float vHeight;
      void main() {
        vec2 corner = position.xy * vec2(place.w, place.w * 0.55);
        vec4 p = viewMatrix * vec4(place.xyz, 1.0);
        p.xy += corner;
        vUv = uv;
        vTone = tone;
        vHeight = place.y + corner.y;
        gl_Position = projectionMatrix * p;
      }`,
    fragmentShader: `uniform sampler2D map; uniform float density; varying vec2 vUv; varying vec3 vTone; varying float vHeight;
      void main() {
        float a = texture2D(map, vUv).a * density * smoothstep(0.0, 0.3, vHeight) * (1.0 - smoothstep(0.7, ${SMOKE_TOP.toFixed(2)}, vHeight));
        if (a < 0.004) discard;
        gl_FragColor = vec4(vTone, a);
        #include <colorspace_fragment>
      }`,
  });
  const mesh = new THREE.Mesh(geometry, material);
  mesh.frustumCulled = false;
  mesh.visible = false;
  scene.add(mesh);

  // most of it behind the flies, a few low wisps before the booth
  const puffs = Array.from({ length: SMOKE_PUFFS }, (_, i) => {
    const front = i % 6 === 0;
    return {
      x: -8 + ((i * 7.31) % 16),
      y: front ? 0.22 : 0.35 + (i % 4) * 0.12,
      z: front ? 1.7 + (i % 3) * 0.25 : -5 + ((i * 1.73) % 4.2),
      width: front ? 1.8 : 2.4 + (i % 5) * 0.3,
      speed: (i % 2 ? 1 : -1) * (0.08 + (i % 7) * 0.02),
    };
  });
  const base = new THREE.Color(0x8d86ad), mixed = new THREE.Color();
  let time = 0;
  return {
    mesh,
    // lamps: [{x, colour: THREE.Color, strength}], the light the smoke stands in
    update(dt, cue, lamps) {
      mesh.visible = Boolean(cue);
      if (!cue) return;
      const step = Math.min(dt, 0.05);
      time += step;
      material.uniforms.density.value = 0.75 + 0.2 * cue.drop;
      puffs.forEach((p, i) => {
        p.x += p.speed * step * (1 + cue.energy + cue.drop * 4);
        if (p.x > 8) p.x -= 16;
        if (p.x < -8) p.x += 16;
        places.set([p.x, p.y + Math.sin(time * 0.4 + i) * 0.08 + cue.drop * 0.2, p.z, p.width * (1 + cue.drop * 0.35)], i * 4);
        mixed.copy(base).multiplyScalar(0.85);
        for (const lamp of lamps) {
          const near = 1 - Math.abs(lamp.x - p.x) / 2.6;
          if (near > 0) mixed.lerp(lamp.colour, Math.min(1, near * lamp.strength * 2.5));
        }
        mixed.toArray(colours, i * 3);
      });
      place.needsUpdate = colour.needsUpdate = true;
    },
  };
}
