// The way out of all that sounds: the music, by its limiter and a gain that goes down under a voice, and beside it
// whoever speaks or rings. Together they may be louder than the loudspeakers can be, so the last of all is a soft
// ceiling. It leaves alone whatever is under KNEE -- that is all the limiter lets out -- and nothing passes 1.
export const KNEE = 0.97;
const WIDEST = 4; // the loudest that is told from another, times full scale
const POINTS = 8193;

export function ceiling(x) {
  const over = Math.abs(x) - KNEE;
  return over <= 0 ? x : Math.sign(x) * (KNEE + (1 - KNEE) * Math.tanh(over / (1 - KNEE)));
}

// { context, music, all }: the music goes into `music`, everything else into `all`
export function createWayOut(context) {
  const music = context.createGain();
  const all = context.createGain();
  const shaper = context.createWaveShaper();
  all.gain.value = 1 / WIDEST; // a curve knows only what is between -1 and 1
  shaper.curve = Float32Array.from({ length: POINTS }, (_, i) => ceiling(((2 * i) / (POINTS - 1) - 1) * WIDEST));
  music.connect(all).connect(shaper).connect(context.destination);
  return { context, music, all };
}
