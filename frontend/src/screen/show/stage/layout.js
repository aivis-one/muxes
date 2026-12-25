// From aivis-one/DJMUXES@822ef83: show/stage/layout.js
// Where everything stands, in the world and on the screen. Pure arithmetic, tested by node.
export const FOV = 27;
const TAN = Math.tan((FOV * Math.PI) / 360);
// what must always be in view, at the depth of the flies
export const FRAME = { left: -6.5, right: 5.9, bottom: -1.0, top: 6.1 };

export const PLACES = {
  dj: { x: -1.0, z: 0, yaw: 0.34 }, // the middle, nearer the left
  mc: { x: 3.0, z: 0, yaw: -0.38 }, // the right
  fir: { x: -4.65, z: -0.6 },
};
// boxes in a fly's own space: the raised hands and the hat included
export const FLY_BOX = { x: [-1.65, 1.65], y: [0, 3.95], z: [-0.4, 0.7] };
export const BOOTH = { width: 2.9, z: 1.3 };
export const BOOTH_BOX = { x: [-1.45, 1.45], y: [0, 1.2], z: [0.5, BOOTH.z] };

export function cameraFor(width, height) {
  const aspect = width / height;
  const w = FRAME.right - FRAME.left;
  const h = FRAME.top - FRAME.bottom;
  return {
    x: (FRAME.left + FRAME.right) / 2,
    y: (FRAME.bottom + FRAME.top) / 2,
    z: Math.max(h / (2 * TAN), w / (2 * TAN * aspect)),
  };
}

export function toScreen([x, y, z], width, height) {
  const c = cameraFor(width, height);
  const f = height / 2 / TAN / (c.z - z);
  return [width / 2 + (x - c.x) * f, height / 2 - (y - c.y) * f];
}

// screen rectangle round a box that stands at `place`
function around(box, place, width, height) {
  const cos = Math.cos(place.yaw), sin = Math.sin(place.yaw);
  let left = Infinity, top = Infinity, right = -Infinity, bottom = -Infinity;
  for (const x of box.x) for (const y of box.y) for (const z of box.z) {
    const [sx, sy] = toScreen([place.x + x * cos + z * sin, y, place.z - x * sin + z * cos], width, height);
    left = Math.min(left, sx);
    right = Math.max(right, sx);
    top = Math.min(top, sy);
    bottom = Math.max(bottom, sy);
  }
  return { x: left, y: top, w: right - left, h: bottom - top };
}

// every rectangle of the screen, in CSS pixels
export function layout(width, height) {
  const u = Math.min(height, width * 0.5625) / 100; // one hundredth of the 16:9 picture that fits
  const edge = 1.6 * u;
  const dj = around(FLY_BOX, PLACES.dj, width, height);
  const mc = around(FLY_BOX, PLACES.mc, width, height);
  const booth = around(BOOTH_BOX, PLACES.dj, width, height);
  const top = edge;
  // the bubble: above the MC and beside it, down to just over its head
  const left = mc.x - mc.w * 0.12;
  const bubble = { x: left, y: top, w: width - edge - left, h: mc.y - top - 1.5 * u };
  const now = { x: edge, y: top, w: 50 * u, h: 14 * u };
  const queue = { x: now.x + now.w + edge, y: top, w: Math.min(40 * u, left - now.x - now.w - 2 * edge), h: 14 * u };
  // the code: beside the MC or under it, whichever lets it be larger (a phone reads a larger one from further)
  const side = Math.min(19 * u, Math.max(width - (mc.x + mc.w) - 2 * edge, (height - (mc.y + mc.h) - 2 * edge) / 1.22));
  const code = { x: width - edge - side, y: height - edge - side * 1.22, w: side, h: side * 1.22 };
  return { u, dj, mc, booth, bubble, now, queue, code };
}
