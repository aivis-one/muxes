// From aivis-one/DJMUXES@822ef83: show/fly/beat.js
// From spectrum bytes to music = {level, bass, beat, playing}. Pure arithmetic, tested by node.
// beat is a pulse: 1 at a kick, dying away until the next one.

export function createDetector() {
  const music = { level: 0, bass: 0, beat: 0, playing: false };
  let average = 0, spread = 0, previous = 0, raw = 0, since = 9, quiet = 9, armed = true, first = true;

  return function step(bins, dt, binHz) {
    if (!(dt > 0)) return music;
    dt = Math.min(dt, 0.25);
    const low = Math.max(1, Math.round(40 / binHz));
    const high = Math.max(low + 1, Math.round(160 / binHz));
    const top = Math.min(bins.length, Math.round(8000 / binHz));
    let bass = 0, level = 0;
    for (let i = low; i <= high; i++) bass += bins[i];
    for (let i = 0; i < top; i++) level += bins[i];
    bass /= (high - low + 1) * 255;
    level /= top * 255;
    const now = bass; // two frames together: a hiss from frame to frame evens out, a kick stays
    bass = first ? now : (now + raw) / 2;
    raw = now;

    quiet = level < 0.02 && bass < 0.05 ? quiet + dt : 0;
    music.playing = quiet < 1;
    if (first) average = bass;
    first = false;
    since += dt;
    music.beat *= Math.exp(-dt * 9);
    if (bass < average) armed = true;
    // a kick stands clearly above the recent bass; ripple and noise do not
    if (music.playing && armed && since > 0.28 && bass > 0.2 && bass > previous + 0.02 &&
        bass - average > Math.max(0.12, spread * 1.1)) {
      music.beat = 1;
      armed = false;
      since = 0;
    }
    const k = 1 - Math.exp(-dt);
    average += (bass - average) * k;
    spread += (Math.abs(bass - average) - spread) * k;
    previous = bass;
    music.level = level;
    music.bass = bass;
    return music;
  };
}

export function createBeat(analyser) {
  analyser.fftSize = 2048;
  analyser.smoothingTimeConstant = 0.2;
  analyser.minDecibels = -85;
  analyser.maxDecibels = -10;
  const bins = new Uint8Array(analyser.frequencyBinCount);
  const binHz = analyser.context.sampleRate / analyser.fftSize;
  const step = createDetector();
  return (dt) => {
    analyser.getByteFrequencyData(bins);
    return step(bins, dt, binHz);
  };
}

// A silent beat for before the music is switched on.
export function createSimulated(bpm = 124) {
  const music = { level: 0.45, bass: 0.55, beat: 0, playing: true };
  let phase = 0;
  return (dt) => {
    phase = (phase + (Math.min(dt, 0.25) * bpm) / 60) % 1;
    music.beat = Math.exp((-phase * 60 * 9) / bpm);
    return music;
  };
}
