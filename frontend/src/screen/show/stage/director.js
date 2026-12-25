// From aivis-one/DJMUXES@822ef83: show/stage/director.js
// What the light does with the sound: bass, middle and highs apart, the sharp rise, calm. Pure arithmetic,
// tested by node. Flash limit: every brightness here rises only inside a short window, and windows open
// at least a third of a second apart, together with the pulse of club.js, so the whole picture never
// brightens more than three times a second.
export const RISE_WINDOW = 0.12;
const DROP_HOLD = 2.5; // seconds the strong moment lasts
const DROP_REST = 8; // and the least time to the next one
const BANDS = { low: [40, 160], mid: [300, 2000], high: [4000, 10000] };

const clamp01 = (v) => Math.min(1, Math.max(0, v));
const toward = (value, target, dt, tau) => value + (target - value) * (1 - Math.exp(-dt / tau));

function mean(bins, binHz, [from, to]) {
  const first = Math.min(bins.length - 1, Math.max(1, Math.round(from / binHz)));
  const last = Math.min(bins.length - 1, Math.max(first, Math.round(to / binHz)));
  let sum = 0;
  for (let i = first; i <= last; i++) sum += bins[i];
  return sum / ((last - first + 1) * 255);
}

// pulse: the one of club.js (createPulse)
export function createDirector(pulse) {
  const out = { low: 0, mid: 0, high: 0, drop: 0, energy: 0, move: 0, step: 0, figure: 0 };
  const peaks = { low: 0, mid: 0, high: 0 };
  let top = 0, fast = 0, slow = 0, fastBass = 0, slowBass = 0, age = 0;
  let sinceDrop = DROP_REST, window = 0, flashed = 0, kicks = 0, sinceStep = 0, sinceTurn = 0;

  // spectrum: {bins, binHz}, or null before the music is switched on
  return function step(dt, spectrum, music, flash, grid) {
    dt = Math.min(0.25, Math.max(0, dt));
    if (!dt) return out;
    let raw, level, bass;
    if (spectrum) {
      const { bins, binHz } = spectrum;
      raw = Object.fromEntries(Object.entries(BANDS).map(([name, range]) => [name, mean(bins, binHz, range)]));
      level = mean(bins, binHz, [40, 8000]);
      bass = raw.low;
    } else {
      raw = { low: music.beat * 0.5, mid: music.level * 0.6, high: music.level * 0.3 };
      level = music.level;
      bass = music.bass;
    }
    if (!music.playing) {
      raw = { low: 0, mid: 0, high: 0 };
      level = bass = 0;
    }

    // calm music, calm light: how loud it is now against the loudest of the last half minute
    top = Math.max(level, top * Math.exp(-dt / 30), 0.25);
    age += dt;
    out.energy = toward(out.energy, clamp01((level / top - 0.3) / 0.6), dt, 1.2);

    // the drop, or any sharp rise: the last quarter second stands well above the last seconds
    fast = toward(fast, level, dt, 0.25);
    slow = toward(slow, level, dt, 3);
    fastBass = toward(fastBass, bass, dt, 0.25);
    slowBass = toward(slowBass, bass, dt, 3);
    sinceDrop += dt;
    if (age > 2 && sinceDrop >= DROP_REST && fast > 0.2 && (fastBass - slowBass > 0.18 || fast > slow * 1.35 + 0.06)) sinceDrop = 0;

    const target = { drop: sinceDrop < DROP_HOLD ? 1 : 0 };
    for (const name of Object.keys(BANDS)) {
      // each band against its own recent peak: the highs are quiet and must still be seen
      peaks[name] = Math.max(raw[name], peaks[name] * Math.exp(-dt / 6), 0.18);
      target[name] = raw[name] < 0.05 ? 0 : clamp01((raw[name] / peaks[name] - 0.45) / 0.55) * (0.35 + 0.65 * out.energy);
    }

    const beaten = flash - flashed > 0.5;
    flashed = flash;
    window = Math.max(0, window - dt);
    const wanted = Object.keys(target).some((name) => target[name] - out[name] > 0.12);
    if (beaten) window = RISE_WINDOW;
    else if (wanted && pulse.since() >= 0.5) { // no kick to ride on: a window of our own, counted by the pulse too
      pulse.take();
      window = RISE_WINDOW;
    }
    for (const name of Object.keys(target)) {
      if (target[name] < out[name]) out[name] = toward(out[name], target[name], dt, name === "drop" ? 1.2 : 0.3);
      else if (window > 0) out[name] = toward(out[name], target[name], dt, 0.04);
    }

    // colours turn once a bar and the beams' figure once a phrase; without a grid, by the kicks
    if (beaten) kicks++;
    sinceStep += dt;
    sinceTurn += dt;
    if (grid) {
      out.step = grid.bar.index;
      out.figure = grid.phrase.index;
      out.move = (grid.bar.index + grid.bar.phase) * (Math.PI / 2);
    } else {
      if (sinceStep > 1.8 && (kicks >= 4 || sinceStep > 6)) {
        out.step++;
        kicks = sinceStep = 0;
      }
      if (sinceTurn > 16 || (sinceDrop === 0 && sinceTurn > 4)) {
        out.figure++;
        sinceTurn = 0;
      }
      out.move += dt * (0.2 + out.energy * 1.2);
    }
    return out;
  };
}
