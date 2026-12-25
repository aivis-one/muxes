// From aivis-one/DJMUXES@822ef83: show/midnight/sound.js
// Ticks, one great bell, a shimmer, booms and crackle, all made in Web Audio: no file.
// They go past the music's fader, through their own limiter.
// CHANGED: and then not to the speakers but under the one ceiling of all that sounds (show/audio/out.js).
export function createSound(getWay) {
  let context = null, out = null, noise = null, lastBoom = 0;

  function ready() {
    const way = getWay(); // none while there is no sound
    if (!way) return false;
    const now = way.context;
    if (context !== now || !out) {
      context = now;
      out = context.createDynamicsCompressor();
      out.threshold.value = -6;
      out.knee.value = 3;
      out.ratio.value = 20;
      out.attack.value = 0.003;
      out.connect(way.all);
      noise = context.createBuffer(1, context.sampleRate * 2, context.sampleRate);
      const samples = noise.getChannelData(0);
      for (let i = 0; i < samples.length; i++) samples[i] = Math.random() * 2 - 1;
    }
    return true;
  }

  // one sound: up to `level` in `attack` seconds, gone after `length`
  function envelope(at, level, attack, length) {
    const gain = context.createGain();
    gain.gain.setValueAtTime(0, at);
    gain.gain.linearRampToValueAtTime(level, at + attack);
    gain.gain.exponentialRampToValueAtTime(0.0001, at + length);
    gain.connect(out);
    return gain;
  }
  function tone(at, type, frequency, level, attack, length, to) {
    const oscillator = context.createOscillator();
    oscillator.type = type;
    oscillator.frequency.setValueAtTime(frequency, at);
    if (to) oscillator.frequency.exponentialRampToValueAtTime(to, at + length);
    oscillator.connect(envelope(at, level, attack, length));
    oscillator.start(at);
    oscillator.stop(at + length + 0.05);
  }
  function hiss(at, type, frequency, level, attack, length) {
    const source = context.createBufferSource();
    source.buffer = noise;
    source.loop = true;
    const filter = context.createBiquadFilter();
    filter.type = type;
    filter.frequency.value = frequency;
    source.connect(filter).connect(envelope(at, level, attack, length));
    source.start(at, Math.random());
    source.stop(at + length + 0.05);
  }

  return {
    // n = 10 ... 1: a semitone higher each second
    tick(n) {
      if (!ready()) return;
      const at = context.currentTime, pitch = 587 * 2 ** ((10 - n) / 12);
      tone(at, "triangle", pitch, 0.5, 0.004, 0.22);
      tone(at, "sine", pitch * 3, 0.12, 0.002, 0.06);
    },
    midnight() {
      if (!ready()) return;
      const at = context.currentTime;
      // the bell: the partials of a church bell, the low ones ringing longest
      for (const [ratio, level, length] of [[0.5, 0.3, 7], [1, 0.35, 5.5], [1.19, 0.22, 4], [1.5, 0.12, 3], [2, 0.2, 2.6], [2.74, 0.1, 1.6], [3.76, 0.06, 1]]) {
        tone(at, "sine", 262 * ratio, level, 0.006, length);
      }
      hiss(at, "lowpass", 160, 0.8, 0.01, 1.4);
      tone(at, "sine", 90, 0.6, 0.01, 1, 35);
      // a crowd's breath and little bright bells above it
      hiss(at + 0.2, "bandpass", 1400, 0.22, 0.5, 4);
      for (let i = 0; i < 40; i++) {
        tone(at + 0.2 + i * 0.07 + Math.random() * 0.05, "sine", 1568 * 2 ** (Math.floor(Math.random() * 12) / 7), 0.05, 0.01, 0.6);
      }
    },
    // two thin glasses meet: a few high partials, each a pair a little apart so that it shimmers
    clink() {
      if (!ready()) return;
      const at = context.currentTime;
      for (const [frequency, level, length] of [[2093, 0.22, 1.4], [2118, 0.16, 1.2], [3520, 0.12, 0.9], [4978, 0.07, 0.5]]) {
        tone(at, "sine", frequency, level, 0.002, length);
      }
      hiss(at, "highpass", 6000, 0.2, 0.001, 0.05);
    },
    // a rocket has burst
    burst() {
      if (!ready()) return;
      const at = context.currentTime;
      if (at - lastBoom < 0.25 && at >= lastBoom) return;
      lastBoom = at;
      tone(at, "sine", 110, 0.3, 0.008, 0.5, 40);
      hiss(at, "lowpass", 300 + Math.random() * 300, 0.45, 0.01, 0.8);
      for (let i = 0; i < 12; i++) hiss(at + 0.15 + Math.random() * 0.7, "highpass", 2500, 0.06 + Math.random() * 0.08, 0.002, 0.04);
    },
    stop() {
      out?.disconnect();
      out = context = noise = null;
      lastBoom = 0;
    },
  };
}
