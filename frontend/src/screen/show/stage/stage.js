// From aivis-one/DJMUXES@822ef83: show/stage/main.js
// The stage: the club, the flies and their looks, lit by the music.
// CHANGED: it was the script of the donor's page. Here it is a part that is made, told a look and a sound, and taken
// down; the words over it are of the screen (src/screen/screen.ts). The hands on it -- the address, the keys, the
// commands -- and the code, the guests and the MC's voice are not taken. Midnight joins it from outside.
import * as THREE from "three";
import { createBeat, createSimulated } from "../fly/beat.js";
import { Fly, mesh } from "../fly/fly.js";
import { SCENES, SKINS, createSkins, fliesOf, sceneOf } from "../skins/index.js";
import { PROGRAMMES, isProgramme } from "../skins/lights.js";
import { createBooth, createClub, createPulse, createTurn } from "./club.js";
import { createDirector } from "./director.js";
import { FOV, PLACES, cameraFor } from "./layout.js";

// `sign`: the name on the booth. Throws where the browser has no WebGL.
export function createStage(sign) {
  const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: "high-performance" });
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFShadowMap;
  renderer.toneMapping = THREE.NeutralToneMapping;
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(FOV, 1, 0.5, 80);

  // what the glossy things reflect: each scene's room, baked once
  const rooms = new Map();
  function bake({ colour, panels }) {
    const room = new THREE.Scene();
    room.background = new THREE.Color(colour);
    for (const [light, strength, x, y, z, w, h] of panels) {
      const panel = mesh(new THREE.PlaneGeometry(w, h), new THREE.MeshBasicMaterial({ color: new THREE.Color(light).multiplyScalar(strength) }), [x, y, z]);
      panel.lookAt(0, 0, 0);
      room.add(panel);
    }
    const pmrem = new THREE.PMREMGenerator(renderer);
    const { texture } = pmrem.fromScene(room, 0.02);
    pmrem.dispose();
    room.traverse((o) => {
      o.geometry?.dispose();
      o.material?.dispose();
    });
    return texture;
  }
  function reflect(name) {
    if (!rooms.has(name)) rooms.set(name, bake(SCENES[name].room));
    scene.environment = rooms.get(name);
    scene.environmentIntensity = SCENES[name].room.intensity;
  }

  const club = createClub(scene);
  const booth = createBooth(sign);
  const flies = ["dj", "mc"].map((role) => {
    const fly = new Fly({ role });
    const at = PLACES[role];
    const stand = new THREE.Group();
    stand.position.set(at.x, 0, at.z);
    stand.rotation.y = at.yaw;
    stand.add(fly.group);
    if (role === "dj") stand.add(booth.root);
    scene.add(stand);
    return fly;
  });
  flies[1].phase = 16; // elsewhere in its round of moves
  const skins = createSkins(scene, flies);

  const names = Object.keys(SKINS); // the first one is the evening's
  // what is asked for; the whole picture changes with it, so it is put on when the pulse lets it
  const wanted = { flies: SKINS[names[0]].flies, scene: SKINS[names[0]].scene };
  function dress() {
    if (skins.flies !== wanted.flies) skins.setFlies(wanted.flies);
    if (skins.scene === wanted.scene) return;
    skins.setScene(wanted.scene);
    reflect(skins.scene);
    club.paint(skins.palette);
    booth.paint(skins.palette.neon);
  }

  // the light programmes, the first one by default
  let light = Object.keys(PROGRAMMES)[0], nextLight = light;

  function resize() {
    const w = innerWidth, h = innerHeight;
    // Intel graphics on a 2880x1800 panel: never more than about three million pixels
    renderer.setPixelRatio(Math.min(devicePixelRatio, 1.5, Math.sqrt(3.2e6 / (w * h))));
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    const at = cameraFor(w, h);
    camera.position.set(at.x, at.y, at.z);
    camera.updateProjectionMatrix();
  }
  addEventListener("resize", resize);
  resize();

  // every look is drawn once before the start: its parts, pictures and shaders are then ready, and the
  // first switch to it costs no more than a later one
  const first = { ...wanted };
  for (const name of names) {
    Object.assign(wanted, { flies: SKINS[name].flies, scene: SKINS[name].scene });
    dress();
    renderer.render(scene, camera);
  }
  Object.assign(wanted, first);
  dress();

  // music: the player's own analyser once it plays, a silent simulated beat before
  let read = createSimulated();
  let heard = null;
  let counts = () => null; // where the track is in its beat grid, if it has one
  const pulse = createPulse();
  const direct = createDirector(pulse);
  let spectrum = null;
  const lit = { level: 0, bass: 0, beat: 0, playing: false };

  let last = null;
  let drawnAt = -Infinity;
  const alone = createTurn();
  function frame(now) {
    drawnAt = performance.now();
    const dt = last === null ? 0 : Math.min(0.25, Math.max(0, (now - last) / 1000));
    last = now;
    const music = read(dt);
    if (spectrum) heard.getByteFrequencyData(spectrum.bins);
    // the measured beat where the track has one, else the beat heard in the sound
    const grid = counts();
    const beat = grid && music.playing && music.bass > 0.12 ? Number(grid.beat.phase < 0.25) : music.beat;
    const flash = pulse(dt, beat);
    const cue = direct(dt, spectrum, music, flash, grid);
    if (nextLight !== light && pulse.ready()) light = nextLight;
    if ((wanted.flies !== skins.flies || wanted.scene !== skins.scene) && pulse.ready()) dress();
    const bass = lit.bass + (music.bass - lit.bass) * (1 - Math.exp(-dt * 3)); // the light swells with the bass, never flickers with it
    Object.assign(lit, music, { bass });
    lit.beat = flash; // everything that brightens goes by the slow pulse
    for (const fly of flies) fly.update(dt, music);
    skins.update(dt, lit);
    club.update(dt, lit, flash, cue, PROGRAMMES[light]);
    booth.update(dt, music, flash);
    renderer.render(scene, camera);
  }
  renderer.setAnimationLoop(frame);

  // a hidden tab is not a slow frame; a lost graphics context comes back by itself
  const shown = () => (last = null);
  document.addEventListener("visibilitychange", shown);
  renderer.domElement.addEventListener("webglcontextlost", (e) => e.preventDefault());
  renderer.domElement.addEventListener("webglcontextrestored", () => {
    rooms.forEach((texture) => texture.dispose());
    rooms.clear();
    reflect(skins.scene);
    last = null;
  });

  return {
    canvas: renderer.domElement,
    flies,
    // may a light over the picture brighten now: the turn is one for it and for the club. While no frame is drawn, the
    // graphics being lost, the pulse of the club stands, and those who wait for it would all come at once
    mayBrighten: () => (performance.now() - drawnAt > 500 ? alone() : pulse.ready()),
    // how far apart the turns of the light are, seconds; with nothing said, as ever
    apart: pulse.apart,
    // an unknown name changes nothing
    wear(look) {
      if (fliesOf(look.flies)) wanted.flies = look.flies;
      if (sceneOf(look.scene)) wanted.scene = look.scene;
      if (isProgramme(look.light)) nextLight = look.light;
    },
    hear(analyser, grid) {
      counts = grid;
      if (analyser === heard) return;
      heard = analyser;
      read = createBeat(heard);
      spectrum = { bins: new Uint8Array(heard.frequencyBinCount), binHz: heard.context.sampleRate / heard.fftSize };
    },
    // the MC speaks: its mouth, its wings and its free hand
    talk(on) {
      flies[1].talk(on);
    },
    close() {
      renderer.setAnimationLoop(null);
      removeEventListener("resize", resize);
      document.removeEventListener("visibilitychange", shown);
      renderer.dispose();
      renderer.forceContextLoss(); // the browser keeps few of them, and takes its time to let one go
    },
  };
}
