// From aivis-one/DJMUXES@822ef83: show/skins/lights.js
// A club's three-point light: one key that casts the only shadow, two coloured rims behind.
import * as THREE from "three";

export function clubLights({ key, rimLeft, rimRight, sky, ground }) {
  const sun = new THREE.DirectionalLight(key, 2.4);
  sun.position.set(-3, 6, 5);
  sun.target.position.set(0, 1.5, 0);
  sun.castShadow = true;
  sun.shadow.bias = -0.0004;
  sun.shadow.normalBias = 0.03;
  sun.shadow.radius = 4;
  Object.assign(sun.shadow.camera, { left: -7, right: 6, top: 6, bottom: -3, near: 1, far: 18 }); // the whole stage
  sun.shadow.mapSize.set(2048, 1024);
  const rim = (colour, x) => {
    const light = new THREE.DirectionalLight(colour, 3);
    light.position.set(x, 3, -4);
    return light;
  };
  const left = rim(rimLeft, -4);
  const right = rim(rimRight, 4);
  const fill = new THREE.HemisphereLight(sky, ground, 0.9);
  return {
    objects: [sun, sun.target, left, right, fill],
    update(dt, music) {
      left.intensity = 2.4 + music.beat * 2.6;
      right.intensity = 2.4 + music.bass * 1.6;
    },
  };
}

// The named light programmes, switched by the command "light" as skins are by "skin". The first one is
// the evening's. colours: null takes the skin's beams; a fixed three are the old colour music: bass,
// middle, highs. null for the whole programme is the plain club with no smoke.
export const PROGRAMMES = {
  show: { colours: null },
  colours: { colours: [0xff2b2b, 0x35ff6a, 0x2f6bff] },
  off: null,
};
export const isProgramme = (name) => typeof name === "string" && Object.hasOwn(PROGRAMMES, name);
