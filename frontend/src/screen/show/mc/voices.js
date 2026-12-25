// From aivis-one/DJMUXES@822ef83: show/mc/voices.js
// The MC's voice, chosen by ear: a wing beat that seems to say the words of the bubble, with no
// words in it. All in Web Audio, no file. speech() is pure (tested by node); speak() builds the sound in
// any audio context, offline too. The same line always sounds the same.

const CEILING = 0.65; // nothing goes over -3.7 dBFS
const MOST = 80; // syllables; a phrase of the show has about 45

// base: the wing's pitch, Hz. long, stressed, gap: seconds and times. tilt: how fast the overtones fade.
// bright: where the voice stays heard over the music, Hz. lead: the "bz-z" before the first word, s.
// wings: how much of the bare wing beat is heard past the mouth; mouth: how much of the words (1: a talker).
// hum: the wings never stop between syllables, this loud. sway: she circles, [times a second, cents].
// consonants: how loud they are. top: where the sound ends, Hz.
// level: set by measuring, -17 LUFS.
export const VOICE = {
  base: 172, range: 1.32, long: 0.13, stressed: 1.6, gap: 0.014,
  tilt: 0.8, detune: [1, 1.004], vibrato: [4.5, 30], flutter: [10, 0.1], breath: 0.01, scale: 1.3,
  bright: 1700, shine: 0.4, drive: 1.1, lead: 0.32, level: 1.471,
  wings: 0.45, mouth: 0.6, hum: 0.45, sway: [0.9, 55], consonants: 0.15, top: 3000,
};

// vowel: its two formants, Hz, before the voice's scale
const VOWELS = { а: [800, 1300], о: [520, 920], у: [340, 720], э: [560, 1850], и: [310, 2350], ы: [400, 1600] };
// a soft vowel starts from "и" and goes to its own
const SOFT = { е: "э", ё: "о", ю: "у", я: "а" };
const LATIN = { a: "а", e: "э", i: "и", o: "о", u: "у", y: "ы" };
const DIGITS = "оиаиыаээоэ"; // the vowel heard in each digit's name
const HISS = { с: 6500, з: 5500, ш: 3000, щ: 3600, ж: 2600, ч: 3800, ц: 5500, ф: 4500, х: 1700, s: 6500, z: 5500, f: 4500, h: 1700 };
const TAP = { п: 900, б: 700, т: 3800, д: 3000, к: 1900, г: 1500, р: 1300, p: 900, b: 700, t: 3800, d: 3000, k: 1900, g: 1500, r: 1300 };

const isVowel = (c) => c in VOWELS || c in SOFT || c in LATIN || (c >= "0" && c <= "9");

// the syllables of a word: { vowel, soft, onset: "tap" | "hiss" | "", at (Hz of the consonant), stressed }
function syllables(word) {
  const letters = Array.from(word.toLowerCase());
  const found = [];
  let consonants = [];
  for (const c of letters) {
    if (!isVowel(c)) {
      consonants.push(c);
      continue;
    }
    const tap = consonants.findLast((x) => x in TAP), hiss = consonants.findLast((x) => x in HISS);
    const soft = c in SOFT;
    found.push({
      vowel: soft ? SOFT[c] : c >= "0" && c <= "9" ? DIGITS[c] : LATIN[c] ?? c, soft,
      onset: hiss ? "hiss" : tap ? "tap" : "", noise: HISS[hiss] ?? TAP[tap] ?? 0, yo: c === "ё",
    });
    consonants = [];
  }
  // no vowel is a long "ж-ж-ж" of its own
  if (!found.length) return [{ vowel: "ы", soft: false, onset: "hiss", noise: HISS.ж, stressed: true }];
  // "ё" is always stressed; otherwise the last but one is a fair guess
  const yo = found.findIndex((s) => s.yo);
  const stressed = yo >= 0 ? yo : Math.max(0, found.length - 2);
  return found.map(({ yo: _, ...s }, i) => ({ ...s, stressed: i === stressed }));
}

// a number out of the words, so that two lines differ and one line stays itself
function seeded(text) {
  let seed = 2166136261;
  for (const c of text) seed = Math.imul(seed ^ c.codePointAt(0), 16777619) >>> 0;
  return () => (seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0) / 4294967296;
}

// [{ at, length, from, to, vowel, soft, onset, noise, gain }]: from and to are the wing's pitch in Hz
export function speech(text, voice, longest) {
  const line = String(text ?? "");
  const random = seeded(line);
  const tail = 0.05;
  const out = [];
  let at = voice.lead;
  for (const [, body, end] of line.matchAll(/([^.!?…]+)([.!?…]*)/g)) {
    const sentence = [];
    for (const [word, mark] of body.matchAll(/[\p{L}\p{N}]+(?:-[\p{L}\p{N}]+)*|([,;:—–]|\s-\s)/gu)) {
      if (mark) {
        const last = sentence.at(-1);
        if (last) last.to *= 1.12; // "there is more to come"
        at += 0.2;
        continue;
      }
      for (const syllable of syllables(word)) {
        if (out.length + sentence.length >= MOST) break;
        const length = voice.long * (syllable.stressed ? voice.stressed : 1);
        const tune = (random() - 0.5) * 0.14 + (syllable.stressed ? voice.range - 1 : 0) * 0.5;
        const pitch = voice.base * (1 + tune);
        sentence.push({ ...syllable, at, length, from: pitch, to: pitch * 0.97, gain: syllable.stressed ? 0.95 : 0.75 });
        at += length + voice.gap;
      }
      at += 0.045;
    }
    if (!sentence.length) continue;
    const count = sentence.length;
    const last = sentence.at(-1);
    sentence.forEach((s, i) => {
      // a sentence starts high and comes down
      const fall = 1.08 - 0.16 * (i / Math.max(1, count - 1));
      s.from *= fall;
      s.to *= fall;
    });
    if (end.includes("?")) {
      // the last three syllables climb
      sentence.slice(-3).forEach((s, i, climb) => {
        const up = 1 + ((voice.range - 0.6) * (i + 1)) / climb.length;
        s.from *= up - 0.15;
        s.to *= up + 0.08;
      });
    } else if (end.includes("!")) {
      for (const s of sentence) {
        s.from *= 1.18;
        s.to *= 1.18;
        s.gain = 1;
      }
      last.from *= 1.2;
      last.to *= 0.8; // the jump and the drop
      last.length *= 1.3;
      at += last.length * (0.3 / 1.3);
    } else {
      last.from *= 0.92;
      last.to *= 0.72;
    }
    out.push(...sentence);
    at += 0.26;
  }
  for (const s of out) {
    for (const key of ["from", "to"]) s[key] = Math.min(340, Math.max(115, s[key]));
  }
  const total = lasts(out);
  if (total > longest - tail) {
    const squeeze = (longest - tail) / total;
    for (const s of out) {
      s.at *= squeeze;
      s.length *= squeeze;
    }
  }
  return out;
}

const lasts = (list) => (list.length ? list.at(-1).at + list.at(-1).length : 0);

function curve(shape) {
  const points = new Float32Array(2049);
  for (let i = 0; i < points.length; i++) points[i] = shape(i / 1024 - 1);
  return points;
}

// plays the syllables into `destination` from `start`; returns { duration, stop(when) }
export function speak(context, destination, list, voice, start = context.currentTime) {
  const nodes = [], sources = [];
  const keep = (node) => (nodes.push(node), node);
  const gain = (value = 0) => {
    const node = keep(context.createGain());
    node.gain.value = value;
    return node;
  };
  const filter = (type, frequency, q) => {
    const node = keep(context.createBiquadFilter());
    node.type = type;
    node.frequency.value = frequency;
    node.Q.value = q;
    return node;
  };
  const shaper = (shape) => {
    const node = keep(context.createWaveShaper());
    node.curve = curve(shape);
    return node;
  };
  const source = (node) => (sources.push(node), keep(node));
  const oscillator = (frequency) => {
    const node = source(context.createOscillator());
    node.frequency.value = frequency;
    return node;
  };
  const lfo = ([rate, amount], into) => {
    if (!amount) return;
    const depth = gain(amount);
    oscillator(rate).connect(depth);
    for (const target of into) depth.connect(target);
  };

  // the wings: a low note with many overtones
  const size = 40;
  const real = new Float32Array(size), imag = new Float32Array(size);
  for (let n = 1; n < size; n++) {
    const amount = 1 / n ** voice.tilt;
    const phase = (Math.PI * n * n) / (size * 2); // spread out, so that the peaks stay low
    real[n] = amount * Math.sin(phase);
    imag[n] = amount * Math.cos(phase);
  }
  const wave = context.createPeriodicWave(real, imag);
  const throat = gain(1);
  const wings = voice.detune.map((detune) => {
    const node = oscillator(voice.base * detune);
    node.setPeriodicWave(wave);
    node.connect(gain(0.6 / voice.detune.length)).connect(throat);
    return { node, detune };
  });
  for (const swing of [voice.vibrato, voice.sway]) lfo(swing, wings.map(({ node }) => node.detune));

  // the same hiss every time
  const noise = context.createBuffer(1, context.sampleRate, context.sampleRate);
  const samples = noise.getChannelData(0);
  for (let i = 0, seed = 7; i < samples.length; i++) samples[i] = ((seed = (seed * 48271) % 2147483647) / 2147483647) * 2 - 1;
  const air = source(context.createBufferSource());
  air.buffer = noise;
  air.loop = true;
  air.connect(gain(voice.breath)).connect(throat);

  // the mouth: two formants that move with the vowel and one that stays, to be heard over the music
  const envelope = gain(0);
  const mouth = [filter("bandpass", 800, 4), filter("bandpass", 1500, 6)];
  mouth.forEach((band, i) => throat.connect(band).connect(gain([1.5, 1.8][i] * voice.mouth)).connect(envelope));
  const nose = filter("bandpass", voice.bright, 2);
  throat.connect(nose).connect(gain(voice.shine)).connect(envelope);
  throat.connect(gain(voice.wings)).connect(envelope); // the bare wings, past the mouth

  const consonant = filter("bandpass", 3000, 1.5);
  const click = gain(0);
  air.connect(consonant).connect(click);

  const flutter = gain(1 - voice.flutter[1]);
  lfo(voice.flutter, [flutter.gain]);
  envelope.connect(flutter);

  const body = gain(1);
  flutter.connect(body);
  click.connect(body);
  const tone = body.connect(shaper((x) => Math.tanh(voice.drive * x) / Math.tanh(voice.drive)))
    .connect(filter("highpass", 350, 0)).connect(filter("lowpass", voice.top, 0)).connect(filter("lowpass", voice.top * 1.43, 0));
  const level = gain(voice.level);
  const out = gain(1);
  tone.connect(level).connect(shaper((x) => CEILING * Math.tanh(x / CEILING))).connect(out).connect(destination);

  const duration = lasts(list) + 0.05;
  const pitch = (frequency, time, ramp) => {
    for (const { node, detune } of wings) node.frequency[ramp ? "linearRampToValueAtTime" : "setValueAtTime"](frequency * detune, time);
  };
  if (list.length) pitch(list[0].from * (voice.lead ? 0.6 : 1), start, false);
  if (list.length && voice.lead) {
    // "bzzzip": she flies up to the microphone
    pitch(list[0].from * 1.25, start + list[0].at * 0.9, true);
    envelope.gain.setValueAtTime(0, start);
    envelope.gain.linearRampToValueAtTime(0.7, start + list[0].at * 0.7);
    envelope.gain.linearRampToValueAtTime(voice.hum, start + list[0].at * 0.95);
  }
  // how open the voice stays between syllable i - 1 and syllable i: she ties two that touch with no
  // consonant between, and a fly's wings beat on through every pause until the last word
  const between = (i) => {
    const last = list[i - 1], next = list[i];
    if (!last || !next) return next && voice.lead ? voice.hum : 0;
    const tied = !next.onset && next.at - last.at - last.length < 0.03;
    return Math.max(voice.hum, tied ? 0.45 * Math.min(last.gain, next.gain) : 0);
  };
  list.forEach((s, i) => {
    const from = start + s.at, to = from + s.length;
    const before = s.onset ? Math.min(s.onset === "hiss" ? 0.05 : 0.022, s.length * 0.4) : 0;
    const open = from + before;
    const edge = Math.min(0.018, (to - open) * 0.3);
    if (before) {
      consonant.frequency.setValueAtTime(s.noise, from);
      click.gain.setValueAtTime(0, from);
      click.gain.linearRampToValueAtTime((s.onset === "hiss" ? 0.55 : 1) * voice.consonants, from + before * 0.3);
      click.gain.linearRampToValueAtTime(0, open);
    }
    envelope.gain.setValueAtTime(between(i), open);
    envelope.gain.linearRampToValueAtTime(s.gain, open + edge);
    envelope.gain.setValueAtTime(s.gain, to - edge);
    envelope.gain.linearRampToValueAtTime(between(i + 1), to);
    pitch(s.from, from + s.length * 0.4, true);
    pitch(s.to, to, true);
    mouth.forEach((band, n) => {
      const hz = VOWELS[s.vowel][n] * voice.scale;
      if (s.soft) {
        band.frequency.setValueAtTime(VOWELS.и[n] * voice.scale, from);
        band.frequency.setTargetAtTime(hz, open + s.length * 0.2, 0.015);
      } else band.frequency.setTargetAtTime(hz, from, 0.01);
    });
  });
  // the very end is silent
  out.gain.setValueAtTime(1, start + Math.max(0, duration - 0.06));
  out.gain.linearRampToValueAtTime(0, start + duration);
  for (const node of sources) {
    node.start(start);
    node.stop(start + duration);
  }
  sources[0].onended = () => nodes.forEach((node) => node.disconnect());

  return {
    duration,
    // fade out at once, without a click
    stop(when = context.currentTime) {
      out.gain.cancelScheduledValues(when);
      out.gain.setTargetAtTime(0, when, 0.03);
      for (const node of sources) node.stop(when + 0.2);
    },
  };
}
