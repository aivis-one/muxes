// From aivis-one/DJMUXES@822ef83: show/stage/club.js
// The club that is there in every skin: wall, floor, moving beams, the booth and a microphone stand.
import * as THREE from "three";
import { DECK, ball, canvasTex, mesh } from "../fly/fly.js";
import { BOOTH, PLACES } from "./layout.js";
import { createSmoke } from "./smoke.js";

// a pulse for the light: at most three a second, however fast the music beats
export function createPulse() {
  let since = 9, value = 0, previous = 0, gap = 0.34;
  const pulse = (dt, beat) => {
    dt = Math.max(0, dt); // a step back in time must not blow the light up
    since += dt;
    value *= Math.exp(-dt * 6);
    if (beat - previous > 0.5 && since >= gap) {
      value = 1;
      since = 0;
    }
    previous = beat;
    return value;
  };
  // for another light that brightens: how long since the last rise, and one of its own counted here
  pulse.since = () => (gap === Infinity ? 0 : since);
  pulse.take = () => (since = 0);
  // may the whole picture change now (a programme): with a rise, or a third of a second after the last; it counts as one
  pulse.ready = () => (since === 0 || since >= gap) && ((since = 0), true);
  // CHANGED: added. How far apart the turns are, seconds; Infinity: none is given. Beside another light over the picture
  // they are wider: that light grows for a while, and three gaps of 0.34 s are so near a second that four rises were
  // seen in one (measured, MX-13).
  pulse.apart = (seconds = 0.34) => (gap = seconds);
  return pulse;
}

// CHANGED: added. The same turn by the clock alone, for a light with no picture of the club beside it. What comes within
// one frame is one rise.
export function createTurn(now = () => performance.now()) {
  let last = -Infinity;
  return () => {
    const since = now() - last;
    if (since >= 10 && since < 400) return false;
    if (since >= 400) last = now();
    return true;
  };
}

const radial = () => canvasTex(128, 128, (x) => {
  const g = x.createRadialGradient(64, 64, 0, 64, 64, 64);
  g.addColorStop(0, "rgba(255,255,255,0.9)");
  g.addColorStop(0.5, "rgba(255,255,255,0.3)");
  g.addColorStop(1, "rgba(255,255,255,0)");
  x.fillStyle = g;
  x.fillRect(0, 0, 128, 128);
});

// a velvet curtain lit from the floor, painted once per skin
const wallTexture = ([top, middle, low]) => canvasTex(1024, 512, (x, w, h) => {
  const g = x.createLinearGradient(0, 0, 0, h);
  g.addColorStop(0, top);
  g.addColorStop(0.62, middle);
  g.addColorStop(1, low);
  x.fillStyle = g;
  x.fillRect(0, 0, w, h);
  for (let i = 0; i < 34; i++) {
    const at = (i / 34) * w + Math.sin(i * 7) * 7;
    const fold = x.createLinearGradient(at, 0, at + w / 34, 0);
    fold.addColorStop(0, "rgba(0,0,0,0.45)");
    fold.addColorStop(0.5, "rgba(255,255,255,0.05)");
    fold.addColorStop(1, "rgba(0,0,0,0.45)");
    x.fillStyle = fold;
    x.fillRect(at, 0, w / 34, h);
  }
});

// CHANGED: the sign is the name the texts give, made to fit; the donor had its own name here
const frontTexture = (neon, sign) => canvasTex(1024, 384, (x, w, h) => {
  const hex = `#${neon.toString(16).padStart(6, "0")}`;
  const g = x.createLinearGradient(0, 0, 0, h);
  g.addColorStop(0, "#1d1534");
  g.addColorStop(1, "#08060f");
  x.fillStyle = g;
  x.fillRect(0, 0, w, h);
  x.fillStyle = hex;
  x.globalAlpha = 0.4;
  for (let i = 0; i < 41; i++) {
    const tall = h * (0.08 + 0.2 * Math.abs(Math.sin(i * 1.9) * Math.cos(i * 0.6)));
    x.fillRect(16 + i * 24.4, h - 22 - tall, 14, tall);
  }
  x.globalAlpha = 1;
  x.textAlign = "center";
  x.textBaseline = "middle";
  const letters = (size) => (x.font = `900 ${size}px 'Segoe UI', system-ui, sans-serif`);
  letters(150);
  letters(Math.min(150, Math.floor((150 * (w - 104)) / Math.max(1, x.measureText(sign).width))));
  x.shadowColor = hex;
  x.shadowBlur = 34;
  x.lineWidth = 10;
  x.strokeStyle = hex;
  x.strokeText(sign, w / 2, h * 0.4);
  x.shadowBlur = 8;
  x.fillStyle = "#fff6fb";
  x.fillText(sign, w / 2, h * 0.4);
});

const grooves = () => canvasTex(256, 256, (x) => {
  x.fillStyle = "#0b0a10";
  x.fillRect(0, 0, 256, 256);
  for (let r = 52; r < 124; r += 4) {
    x.strokeStyle = r % 12 ? "#1b1a24" : "#2c2a3a";
    x.beginPath();
    x.arc(128, 128, r, 0, Math.PI * 2);
    x.stroke();
  }
  x.fillStyle = "#ffb02e";
  x.beginPath();
  x.arc(128, 128, 44, 0, Math.PI * 2);
  x.fill();
  x.fillStyle = "#3a1030";
  x.fillRect(118, 92, 20, 14);
});

// The booth in the DJ's own space: it stands with the fly and turns with it.
export function createBooth(sign) {
  const root = new THREE.Group();
  const black = new THREE.MeshPhysicalMaterial({ color: 0x141122, roughness: 0.3, metalness: 0.45, clearcoat: 1 });
  const steel = new THREE.MeshStandardMaterial({ color: 0xcdd0e4, roughness: 0.25, metalness: 0.95 });
  const glowing = new THREE.MeshBasicMaterial({ toneMapped: false });
  const front = new THREE.MeshBasicMaterial({ toneMapped: false });
  const top = DECK.y - 0.07;
  const w = BOOTH.width;
  // solid: a front, two sides and the top
  root.add(mesh(new THREE.BoxGeometry(w, top - 0.02, 0.1), black, [0, (top - 0.02) / 2, BOOTH.z - 0.06]));
  for (const s of [-1, 1]) root.add(mesh(new THREE.BoxGeometry(0.09, top, BOOTH.z - 0.55), black, [s * (w / 2 - 0.045), top / 2, (BOOTH.z + 0.45) / 2]));
  root.add(mesh(new THREE.BoxGeometry(w + 0.12, 0.08, BOOTH.z - 0.5), black, [0, top - 0.04, (BOOTH.z + 0.52) / 2]));
  const face = mesh(new THREE.PlaneGeometry(w - 0.12, top - 0.14), front, [0, top / 2 - 0.01, BOOTH.z]);
  face.castShadow = false;
  root.add(face);
  const strips = [[w, 0.035, 0, top - 0.04], [w, 0.035, 0, 0.03], [0.035, top, -w / 2 + 0.03, top / 2], [0.035, top, w / 2 - 0.03, top / 2]];
  for (const [sw, sh, x, y] of strips) root.add(mesh(new THREE.BoxGeometry(sw, sh, 0.03), glowing, [x, y, BOOTH.z + 0.005]));

  // two turntables with their arms
  const vinyl = new THREE.MeshStandardMaterial({ map: grooves(), roughness: 0.3, metalness: 0.25 });
  const rim = new THREE.MeshStandardMaterial({ color: 0x0b0a10, roughness: 0.3, metalness: 0.4 });
  const records = [-1, 1].map((s) => {
    const x = s * DECK.x;
    root.add(mesh(new THREE.BoxGeometry(0.78, 0.04, 0.6), steel, [x, top + 0.005, DECK.z + 0.04]));
    const r = mesh(new THREE.CylinderGeometry(0.29, 0.29, 0.035, 48), [rim, vinyl, rim], [x, top + 0.045, DECK.z + 0.04]);
    root.add(r);
    const arm = mesh(new THREE.CylinderGeometry(0.013, 0.013, 0.34, 8).rotateX(Math.PI / 2), steel, [x + s * 0.3, top + 0.09, DECK.z]);
    arm.rotation.y = s * 0.45;
    root.add(arm, mesh(new THREE.CylinderGeometry(0.045, 0.055, 0.1, 16), black, [x + s * 0.34, top + 0.07, DECK.z - 0.17]));
    return r;
  });
  // the mixer: knobs, faders and level lamps
  root.add(mesh(new THREE.BoxGeometry(0.42, 0.09, 0.55), black, [0, top + 0.025, DECK.z + 0.04]));
  for (const x of [-0.12, 0, 0.12]) {
    for (const z of [-0.14, -0.02]) root.add(mesh(new THREE.CylinderGeometry(0.033, 0.038, 0.06, 16), steel, [x, top + 0.09, DECK.z + z]));
    root.add(mesh(new THREE.BoxGeometry(0.035, 0.05, 0.07), steel, [x, top + 0.085, DECK.z + 0.14 + x * 0.3]));
  }
  const lamps = [-0.15, -0.09, -0.03, 0.03, 0.09, 0.15].map((x) => {
    const lamp = ball(0.02, new THREE.MeshBasicMaterial({ color: x > 0.08 ? 0xff4a4a : 0x5dffb0, toneMapped: false }), [x, top + 0.075, DECK.z + 0.26]);
    root.add(lamp);
    return lamp;
  });

  let painted = 0xff2f86;
  const fronts = new Map(); // one picture a colour, drawn once: a switch then costs nothing to speak of
  return {
    root,
    paint(colour) {
      painted = colour;
      if (!fronts.has(colour)) fronts.set(colour, frontTexture(colour, sign));
      front.map = fronts.get(colour);
      front.needsUpdate = true;
    },
    update(dt, music, pulse) {
      glowing.color.setHex(painted).multiplyScalar(0.8 + pulse * 0.45);
      front.color.setScalar(0.85 + pulse * 0.2);
      for (const r of records) r.rotation.y -= Math.min(dt, 0.05) * (music.playing ? 3.5 : 0);
      lamps.forEach((l, i) => (l.visible = music.level * 9 + pulse * 2 > i));
    },
  };
}

function micStand() {
  const root = new THREE.Group();
  const steel = new THREE.MeshStandardMaterial({ color: 0xaeb2c8, roughness: 0.3, metalness: 0.95 });
  const dark = new THREE.MeshStandardMaterial({ color: 0x181620, roughness: 0.4, metalness: 0.6 });
  root.add(mesh(new THREE.CylinderGeometry(0.3, 0.34, 0.06, 32), dark, [0, 0.03, 0]));
  root.add(mesh(new THREE.CylinderGeometry(0.022, 0.022, 2.0, 10), steel, [0, 1.02, 0]));
  root.add(mesh(new THREE.CylinderGeometry(0.075, 0.05, 0.34, 16), dark, [0, 2.14, 0]));
  root.add(ball(0.12, steel, [0, 2.36, 0]));
  return root;
}

// cones of light in the air: bright down the middle, gone at the edge and towards the floor
const beamMaterial = () => new THREE.ShaderMaterial({
  uniforms: { colour: { value: new THREE.Color() }, strength: { value: 0 }, haze: { value: 0 }, time: { value: 0 } },
  transparent: true,
  depthWrite: false,
  blending: THREE.AdditiveBlending,
  side: THREE.DoubleSide,
  vertexShader: `varying vec3 vNormal; varying vec3 vView; varying float vAlong; varying vec3 vWorld;
    void main() {
      vWorld = (modelMatrix * vec4(position, 1.0)).xyz;
      vec4 p = modelViewMatrix * vec4(position, 1.0);
      vNormal = normalMatrix * normal;
      vView = -p.xyz;
      vAlong = uv.y;
      gl_Position = projectionMatrix * p;
    }`,
  fragmentShader: `uniform vec3 colour; uniform float strength; uniform float haze; uniform float time;
    varying vec3 vNormal; varying vec3 vView; varying float vAlong; varying vec3 vWorld;
    void main() {
      float edge = pow(abs(dot(normalize(vNormal), normalize(vView))), 2.2);
      // smoke drifting through the beam
      float wisp = sin(vWorld.x * 3.1 + sin(vWorld.y * 1.7 + time * 0.6) * 2.0) * sin(vWorld.y * 2.3 - time * 0.9);
      gl_FragColor = vec4(colour, strength * edge * smoothstep(0.02, 0.85, vAlong) * (1.0 + haze * wisp));
      #include <colorspace_fragment>
    }`,
});

export function createClub(scene) {
  const map = radial();
  const wall = mesh(new THREE.PlaneGeometry(36, 17), new THREE.MeshBasicMaterial({ toneMapped: false }), [-0.3, 7.6, -7]);
  wall.castShadow = false;
  const floorMaterial = new THREE.MeshStandardMaterial({ roughness: 0.34, metalness: 0.35 });
  const floor = mesh(new THREE.PlaneGeometry(36, 16), floorMaterial, [-0.3, -0.02, 0.9]);
  floor.rotation.x = -Math.PI / 2;
  floor.castShadow = false;
  floor.receiveShadow = true;
  scene.add(wall, floor);

  const pool = (x, z, size, opacity) => {
    const p = mesh(new THREE.PlaneGeometry(size, size), new THREE.MeshBasicMaterial({ map, transparent: true, opacity, depthWrite: false, blending: THREE.AdditiveBlending }), [x, 0.01, z]);
    p.rotation.x = -Math.PI / 2;
    p.castShadow = false;
    scene.add(p);
    return p;
  };
  const height = 8.6;
  const cone = new THREE.ConeGeometry(0.95, height, 40, 1, true).translate(0, -height / 2, 0);
  const beams = [-6.2, -3.4, -0.9, 1.6, 4.0, 6.0].map((x, i) => {
    const beam = new THREE.Mesh(cone, beamMaterial());
    beam.position.set(x, height - 0.1, -2.6 - (i % 2) * 1.2);
    scene.add(beam);
    return { beam, pool: pool(x, beam.position.z, 2.6, 0.3), x, i };
  });
  // the MC's own light, from above
  const spot = new THREE.Mesh(cone, beamMaterial());
  spot.position.set(PLACES.mc.x + 0.5, height - 0.1, -1.2);
  spot.rotation.z = -0.06;
  scene.add(spot);
  const spotPool = pool(PLACES.mc.x, 0.2, 3.6, 0.5);
  const djPool = pool(PLACES.dj.x, 0.5, 4.6, 0.4);

  const stand = micStand();
  stand.position.set(PLACES.mc.x + 2.05, 0, -1.7);
  scene.add(stand);

  // colour music on the curtain: bass low in the middle, the middle at the sides, the highs above
  const washes = [["low", -0.3, 1.6, 17, 7], ["mid", -7.5, 4.2, 9, 8], ["mid", 6.9, 4.2, 9, 8], ["high", -0.3, 7.2, 15, 5]].map(([band, x, y, w, h], i) => {
    const wash = mesh(new THREE.PlaneGeometry(w, h), new THREE.MeshBasicMaterial({ map, transparent: true, opacity: 0, depthWrite: false, blending: THREE.AdditiveBlending, toneMapped: false }), [x, y, -6.95 + i * 0.01]);
    wash.castShadow = false;
    wash.visible = false;
    scene.add(wash);
    return { wash, band };
  });
  // narrow beams from the floor at the back: the highs, and the fan of the drop
  const narrow = new THREE.ConeGeometry(0.34, height, 24, 1, true).translate(0, -height / 2, 0).rotateX(Math.PI);
  const risers = [-7.2, -4.6, -2.2, 2.2, 4.6, 7.0].map((x, i) => {
    const beam = new THREE.Mesh(narrow, beamMaterial());
    beam.position.set(x, 0, -5.6);
    beam.visible = false;
    scene.add(beam);
    return { beam, x, i };
  });
  const smoke = createSmoke(scene);
  const lamps = beams.map(() => ({ x: 0, colour: new THREE.Color(), strength: 0 }));

  let time = 0, hazeTime = 0, palette = null;
  const walls = new Map();
  const target = new THREE.Color();
  const BAND = ["low", "mid", "high"];
  // the i-th lamp's colour in a programme: the skin's, turning with the bar, or the three of colour music
  const colourOf = (programme, cue, i) => {
    if (programme.colours) return programme.colours[i % programme.colours.length];
    const all = palette.beams;
    return all[(((i + cue.step) % all.length) + all.length) % all.length];
  };
  return {
    // the colours come from the skin's palette
    paint(next) {
      palette = next;
      const key = palette.wall.join();
      if (!walls.has(key)) walls.set(key, wallTexture(palette.wall));
      wall.material.map = walls.get(key);
      wall.material.needsUpdate = true;
      floorMaterial.color.setHex(palette.floor);
      Object.assign(floorMaterial, { roughness: 0.34, metalness: 0.35, ...palette.gloss });
      beams.forEach(({ beam, pool: p, i }) => {
        const colour = palette.beams[i % palette.beams.length];
        beam.material.uniforms.colour.value.setHex(colour);
        p.material.color.setHex(colour);
      });
      spot.material.uniforms.colour.value.setHex(0xfff2dc);
      spotPool.material.color.setHex(palette.beams[1]);
      djPool.material.color.setHex(palette.neon);
    },
    // cue: director.js; programme: skins/lights.js. Without them, the plain club
    update(dt, music, pulse, cue = null, programme = null) {
      const lit = cue && programme;
      const glide = 1 - Math.exp(-Math.min(dt, 0.25) * 4);
      hazeTime += Math.min(dt, 0.05);
      // the sweep runs faster when the music is louder, and never jumps
      time += Math.min(dt, 0.05) * (music.playing ? 0.55 + music.level * 0.9 : 0.15);
      for (const { beam, pool: p, x, i } of beams) {
        const u = beam.material.uniforms;
        u.time.value = hazeTime;
        u.haze.value = lit ? 0.45 : 0;
        if (!lit) {
          beam.rotation.z = Math.sin(time * (0.8 + (i % 3) * 0.17) + i * 1.9) * 0.42;
          beam.rotation.x = 0.04 + Math.sin(time * 0.6 + i) * 0.1;
          u.colour.value.setHex(palette.beams[i % palette.beams.length]);
          u.strength.value = 0.11 + music.bass * 0.09 + pulse * 0.07;
          p.material.opacity = 0.2 + pulse * 0.14;
        } else {
          // three figures: a loose sweep, a mirrored fan, all crossing over the middle
          const figure = ((cue.figure % 3) + 3) % 3;
          const side = i < beams.length / 2 ? -1 : 1;
          const reach = 0.12 + cue.energy * 0.32 + cue.drop * 0.16;
          const z = figure === 0 ? Math.sin(cue.move * (1 + (i % 3) * 0.2) + i * 1.9) * reach
            : figure === 1 ? side * (0.1 + (0.5 + 0.5 * Math.sin(cue.move + Math.abs(i - 2.5))) * reach)
              : Math.atan2(-x, height) * (0.6 + 0.4 * Math.sin(cue.move)) + Math.sin(cue.move * 2 + i) * reach * 0.3;
          beam.rotation.z += (z - beam.rotation.z) * glide;
          beam.rotation.x += (0.04 + Math.sin(cue.move * 0.7 + i) * 0.14 * cue.energy - beam.rotation.x) * glide;
          u.colour.value.lerp(target.setHex(colourOf(programme, cue, i)), glide);
          const band = cue[BAND[i % 3]];
          u.strength.value = 0.13 + cue.energy * 0.05 + band * 0.3 + cue.drop * 0.25 + pulse * 0.05;
          p.material.opacity = 0.18 + band * 0.4 + cue.drop * 0.25 + pulse * 0.06;
        }
        p.material.color.copy(u.colour.value);
        p.position.x = x + Math.tan(beam.rotation.z) * height;
        p.position.z = beam.position.z - Math.tan(beam.rotation.x) * height;
        lamps[i].x = p.position.x;
        lamps[i].strength = u.strength.value;
        lamps[i].colour.copy(u.colour.value);
      }
      washes.forEach(({ wash, band }, n) => {
        wash.visible = Boolean(lit);
        if (!lit) return;
        wash.material.color.lerp(target.setHex(colourOf(programme, cue, BAND.indexOf(band))), glide);
        wash.material.opacity = cue[band] * (n === 0 ? 0.5 : 0.36) + cue.drop * 0.08;
      });
      for (const { beam, x, i } of risers) {
        const strength = lit ? cue.high * 0.35 + cue.drop * 0.6 : 0;
        beam.visible = strength > 0.004;
        if (!lit) continue;
        const u = beam.material.uniforms;
        u.strength.value = strength;
        u.time.value = hazeTime;
        u.haze.value = 0.45;
        u.colour.value.lerp(target.setHex(colourOf(programme, cue, i + 2)), glide);
        // the drop opens them into a fan
        const open = -Math.sign(x) * (0.1 + cue.drop * 0.3) + Math.sin(cue.move * 1.3 + i * 1.3) * (0.1 + cue.energy * 0.2);
        beam.rotation.z += (open - beam.rotation.z) * glide;
      }
      smoke.update(dt, lit ? cue : null, lamps);
      spot.material.uniforms.strength.value = 0.16;
      spotPool.material.opacity = 0.45 + pulse * 0.1;
      djPool.material.opacity = 0.35 + pulse * 0.2;
    },
  };
}
