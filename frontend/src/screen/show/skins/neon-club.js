// From aivis-one/DJMUXES@822ef83: show/skins/neon-club.js
// The neon club's own things: lasers as thin quads of light, a wall of an equaliser, lines on the floor.
// They swell with the slow pulse and the smoothed bass the stage hands on: nothing here flashes.
import * as THREE from "three";

const PINK = 0xff2fb0, CYAN = 0x23e0ff, VIOLET = 0x8a4bff;
const COLUMNS = 34, CELLS = 11;

const light = (colour, opacity) => new THREE.MeshBasicMaterial({ color: colour, transparent: true, opacity, depthWrite: false, blending: THREE.AdditiveBlending, toneMapped: false, side: THREE.DoubleSide });

export function neonClub() {
  // the equaliser: columns of small lamps across the back wall
  const cells = new THREE.InstancedMesh(new THREE.PlaneGeometry(0.34, 0.2), new THREE.MeshBasicMaterial({ toneMapped: false }), COLUMNS * CELLS);
  const at = new THREE.Object3D();
  const pink = new THREE.Color(PINK), cyan = new THREE.Color(CYAN);
  const tones = Array.from({ length: COLUMNS }, (_, i) => new THREE.Color().lerpColors(pink, cyan, i / (COLUMNS - 1)));
  const shade = new THREE.Color();
  for (let i = 0; i < COLUMNS; i++) {
    for (let j = 0; j < CELLS; j++) {
      at.position.set(-7.8 + i * 0.47, 0.25 + j * 0.32, -6.6);
      at.updateMatrix();
      cells.setMatrixAt(i * CELLS + j, at.matrix);
      cells.setColorAt(i * CELLS + j, shade.copy(tones[i]).multiplyScalar(0.02));
    }
  }
  // lasers: a fan from each side of the back, slowly opening and closing
  const beam = new THREE.PlaneGeometry(0.045, 15).translate(0, 7.5, 0);
  const lasers = [[-6.8, PINK, 1], [6.6, CYAN, -1]].flatMap(([x, colour, side]) => {
    const material = light(colour, 0.5);
    return [0, 1, 2, 3].map((n) => {
      const ray = new THREE.Mesh(beam, material);
      ray.position.set(x, 0.1, -6.3 + n * 0.02);
      return { ray, material, side, n };
    });
  });
  const lines = [[1.9, PINK], [-2.6, VIOLET], [-4.6, CYAN]].map(([z, colour]) => {
    const line = new THREE.Mesh(new THREE.PlaneGeometry(26, 0.045), light(colour, 0.5));
    line.rotation.x = -Math.PI / 2;
    line.position.set(-0.3, 0.012, z);
    return line;
  });
  let time = 0, shown = -1;
  return {
    objects: [cells, ...lasers.map((l) => l.ray), ...lines],
    update(dt, music) {
      time += Math.min(dt, 0.05);
      for (const { ray, material, side, n } of lasers) {
        ray.rotation.z = -side * (0.18 + n * 0.22 + 0.16 * Math.sin(time * 0.35 + n * 0.6));
        material.opacity = 0.3 + 0.25 * music.bass;
      }
      // the columns move twelve times a second, like lamps; their height follows the loudness
      const tick = Math.floor(time * 12);
      if (tick === shown) return;
      shown = tick;
      const loud = music.playing ? 0.25 + 0.75 * Math.min(1, music.bass) : 0.1;
      for (let i = 0; i < COLUMNS; i++) {
        const wave = 0.5 + 0.3 * Math.sin(time * 2.1 + i * 0.55) + 0.2 * Math.sin(time * 3.4 - i * 1.3);
        const height = 1 + Math.round(wave * loud * (CELLS - 1));
        for (let j = 0; j < CELLS; j++) cells.setColorAt(i * CELLS + j, shade.copy(tones[i]).multiplyScalar(j < height ? 0.34 : 0.02));
      }
      cells.instanceColor.needsUpdate = true;
    },
  };
}
