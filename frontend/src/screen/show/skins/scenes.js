// From aivis-one/DJMUXES@822ef83: show/skins/scenes.js
// The scenes: what stands behind the flies, its colours, its lights and the room its gloss reflects.
import { goldenHall } from "./golden-hall.js";
import { clubLights } from "./lights.js";
import { neonClub } from "./neon-club.js";
import { winter } from "./winter.js";

// a dark room with a few bright panels: [colour, strength, x, y, z, width, height]
const darkRoom = {
  colour: 0x1b1830,
  intensity: 0.55,
  panels: [[0xffffff, 5, -4, 4, 5, 3, 2], [0x55aaff, 3, -6, 1, -2, 2, 5], [0xff4fa0, 3, 6, 1, -1, 2, 5], [0xffd9a8, 1.5, 3, 5, 3, 3, 1]],
};

export const SCENES = {
  winter: {
    palette: { beams: [0xff3d9a, 0x39a7ff, 0xffb347, 0x8a55ff], neon: 0xff2f86, floor: 0x1b0f22, wall: ["#07051a", "#2a1650", "#3a1230"] },
    room: darkRoom,
    lights: () => clubLights({ key: 0xffe4c4, rimLeft: 0x39a7ff, rimRight: 0xff3d9a, sky: 0x6a7cc0, ground: 0x3a1c14 }),
    scenery: winter,
  },
  "neon-club": {
    // gloss: the floor shines like dark glass; no second picture of the scene is drawn for it
    palette: { beams: [0xff2fb0, 0x23e0ff, 0x8a4bff], neon: 0xff2fb0, floor: 0x0d0b16, gloss: { roughness: 0.16, metalness: 0.6 }, wall: ["#030208", "#140d2a", "#0a0614"] },
    room: { ...darkRoom, intensity: 0.7 },
    lights: () => clubLights({ key: 0xdfe4ff, rimLeft: 0xff2fb0, rimRight: 0x23e0ff, sky: 0x5a4a90, ground: 0x140a20 }),
    scenery: neonClub,
  },
  "golden-hall": {
    palette: { beams: [0xffd27a, 0xff9d3c, 0xfff0d0], neon: 0xffc45c, floor: 0x1c140c, gloss: { roughness: 0.24, metalness: 0.55 }, wall: ["#160604", "#5a1e0e", "#24090a"] },
    // warm and bright on every side: gold is only as golden as what it reflects
    room: {
      colour: 0x5a4022,
      intensity: 0.9,
      panels: [[0xfff0cc, 6, -4, 4, 5, 3, 2], [0xffc45c, 4, -6, 1, -2, 2, 5], [0xffb04a, 4, 6, 1, -1, 2, 5], [0xffe2a8, 3, 3, 5, 3, 3, 1], [0xffd488, 2, 0, 0, 7, 8, 2]],
    },
    lights: () => clubLights({ key: 0xfff0d8, rimLeft: 0xffb050, rimRight: 0xffe8c0, sky: 0xb09878, ground: 0x2a1c10 }),
    scenery: goldenHall,
  },
  plain: {
    palette: { beams: [0xdfe6ff, 0x9db4ff, 0xffffff], neon: 0x7aa8ff, floor: 0x14151c, wall: ["#05060a", "#161a2a", "#0b0d14"] },
    room: darkRoom,
    lights: () => clubLights({ key: 0xfff4e8, rimLeft: 0x7aa8ff, rimRight: 0xffffff, sky: 0x8a93b0, ground: 0x2a2018 }),
  },
};
