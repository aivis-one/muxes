// From aivis-one/DJMUXES@822ef83: show/audio/player.js
// Auto-mix engine of auto-dj-ai (MIT, LICENSE.auto-dj-ai.txt).
//
// Per-deck Web Audio graph:
//   <audio> -> source -> low (EQ) -> trim(gain) -> fader(gain) -> out
//     low   : the bass, which changes hands in a transition
//     trim  : per-track loudness normalization
//     fader : equal-power crossfade
// and after the limiter one gain more, for midnight.
//
// CHANGED: of the engine only the plain fade is here. The mix on the beat, the tempo, the hand controls, the meters
// and the bands that never moved without them (middle, highs) are not taken. A track sounds to its `cueOut` and no
// further: what the element says of the file's length is wrong for AAC, and for MP3 with no Xing header.

import { FADE_SECONDS } from "./logic.js";
import { createWayOut } from "./out.js";

const CURVE_POINTS = 64;
const TICK_MS = 160;
const LOW_FREQ = 150;             // lowshelf — kick/bass
const BASS_CUT_DB = -26;          // deep low cut (bass swap)
const PLAYBACK_TARGET_LUFS = -14; // every track is trimmed toward this loudness
const MAX_BOOST_DB = 12;          // how far a quiet track may be raised (limiter catches peaks)
const PLAY_TIMEOUT_MS = 8000;

export class AutoDjPlayer {
  // getNextTrack() -> the track to go to or null; onStarted(track): it sounds, a fade to it has begun;
  // onFailed(track): its file does not play; onFinished(track): it is over and nothing follows; onProgress()
  constructor({ getNextTrack, onStarted, onFailed, onFinished, onProgress }) {
    Object.assign(this, { getNextTrack, onStarted, onFailed, onFinished, onProgress });
    this.context = null;
    this.analyser = null;
    this.out = null;
    this.decks = [];
    this.activeDeckIndex = 0;
    this.currentTrack = null;
    this.incoming = null;        // the track a transition goes to, from its loading on
    this.isTransitioning = false;
    this.monitorTimer = null;
    this.transitionTimer = null; // set while two decks sound
    this.leaving = null;         // the id of the track to be left as soon as there is where to go
    this.revivedAt = -Infinity;
    this.closed = false;
    this.level = 1;              // how loud the whole evening is
    this.resting = false;
  }

  // 0 to 1: how loud the whole evening is.
  fadeMusic(value) {
    if (value === this.level) return;
    this.level = value;
    this.fader?.gain.setTargetAtTime(value, this.context.currentTime, 0.05);
  }

  // The sounding decks wait, then go on from where they were. Meanwhile nothing begins and nothing goes over; a transition
  // that has begun comes to its end unheard. Said again and again while it lasts.
  rest(on) {
    const woken = this.resting && !on;
    this.resting = on;
    if (on) {
      // the one that is still loading is let be: to pause it would look like a file that does not play
      const loading = this.isTransitioning && !this.transitionTimer ? this.decks[1 - this.activeDeckIndex] : null;
      if (!this.currentTrack) return;
      for (const deck of this.decks) if (deck !== loading) deck.audio.pause();
    } else if (woken) {
      this.revivedAt = -Infinity;
      this.revive();
      this.step();
    }
  }

  async start(track, startAt) {
    await this.ensureAudio();
    try {
      await this.playOnDeck(this.activeDeckIndex, track, startAt, 1);
    } catch (error) {
      if (!this.closed) this.empty(this.decks[this.activeDeckIndex]);
      throw error;
    }
    if (this.closed) return;
    this.currentTrack = track;
    this.onStarted(track);
    this.startMonitor();
  }

  // CHANGED: added. Leave this track: now, or once the next one is there.
  leave(id) {
    if (id !== this.currentTrack?.id && !(this.transitionTimer && id === this.incoming.id)) return;
    if (this.transitionTimer && id === this.currentTrack.id) return; // it is being left
    this.leaving = id;
    this.step();
  }

  // CHANGED: added. What people hear, and where it is: in a transition, the track that comes.
  get sounding() {
    if (!this.currentTrack) return null;
    const [track, index] = this.transitionTimer
      ? [this.incoming, 1 - this.activeDeckIndex]
      : [this.currentTrack, this.activeDeckIndex];
    return { id: track.id, position: this.decks[index].audio.currentTime };
  }

  // CHANGED: added. Where a voice may join the music, while there is sound at all.
  get way() {
    return this.context?.state === "running" ? this.out : null;
  }

  get position() {
    return this.currentTrack ? this.decks[this.activeDeckIndex].audio.currentTime : 0;
  }

  close() {
    this.closed = true;
    window.clearInterval(this.monitorTimer);
    window.clearTimeout(this.transitionTimer);
    this.currentTrack = null;
    for (const deck of this.decks) this.empty(deck);
    void this.context?.close();
  }

  async ensureAudio() {
    if (this.context) {
      if (this.context.state === "suspended") await this.context.resume();
      return;
    }

    this.context = new AudioContext();

    // Master bus: deck mix -> masterGain -> limiter -> the way out. The limiter prevents clipping
    // when two tracks overlap.
    this.masterGain = this.context.createGain();
    this.limiter = this.context.createDynamicsCompressor();
    this.limiter.threshold.value = -2; // dB
    this.limiter.knee.value = 0;
    this.limiter.ratio.value = 20;      // limiter-like
    this.limiter.attack.value = 0.003;
    this.limiter.release.value = 0.25;
    this.masterGain.connect(this.limiter);
    this.fader = this.context.createGain();
    this.fader.gain.value = this.level;
    this.out = createWayOut(this.context); // CHANGED: was the destination itself
    this.limiter.connect(this.fader).connect(this.out.music);
    this.analyser = this.context.createAnalyser(); // what the flies and the light hear
    this.masterGain.connect(this.analyser);

    this.decks = [this.createDeck(), this.createDeck()];
  }

  createDeck() {
    const audio = new Audio();
    audio.preload = "auto";

    const source = this.context.createMediaElementSource(audio);

    const low = this.context.createBiquadFilter();
    low.type = "lowshelf";
    low.frequency.value = LOW_FREQ;
    low.gain.value = 0;

    const trim = this.context.createGain();
    const gain = this.context.createGain();
    gain.gain.value = 0;

    source.connect(low).connect(trim).connect(gain).connect(this.masterGain);

    const deck = { audio, low, trim, gain };
    audio.addEventListener("ended", () => this.step());
    audio.addEventListener("error", () => this.handleDeckError(deck));
    return deck;
  }

  handleDeckError(deck) {
    if (!this.currentTrack) return; // the first track of all: start() has the refusal of play()
    const active = this.decks[this.activeDeckIndex];
    if (this.transitionTimer) {
      // a deck that fails during a fade ends or cancels that fade
      window.clearTimeout(this.transitionTimer);
      this.transitionTimer = null;
      if (deck === active) this.finalizeTransition();
      else this.dropIncoming();
    } else if (deck === active) {
      this.onFailed(this.currentTrack);
      this.step();
    }
    // while the next track is still loading, transitionNow already handles it
  }

  // Cancel a transition whose incoming deck failed; the outgoing track stays at full.
  dropIncoming() {
    const failed = this.incoming;
    const from = this.decks[this.activeDeckIndex];
    this.empty(this.decks[1 - this.activeDeckIndex]);
    this.settle(from, 1);
    this.isTransitioning = false;
    this.incoming = null;
    this.onFailed(failed);
  }

  // the deck at this volume with its bass on, whatever was planned for it
  settle(deck, volume) {
    const now = this.context.currentTime;
    for (const [param, value] of [[deck.low.gain, 0], [deck.gain.gain, volume]]) {
      param.cancelScheduledValues(now);
      param.value = value;
    }
  }

  // CHANGED: added. Silent, and the file let go: the element would hold it in memory.
  empty(deck) {
    deck.audio.pause();
    deck.audio.removeAttribute("src");
    deck.audio.load();
    this.settle(deck, 0);
  }

  // Per-track loudness trim toward PLAYBACK_TARGET_LUFS.
  computeTrim(analysis) {
    const db = clamp(PLAYBACK_TARGET_LUFS - analysis.loudnessLufs, -24, MAX_BOOST_DB);
    return Math.pow(10, db / 20);
  }

  async playOnDeck(deckIndex, track, startAt, faderVolume) {
    const deck = this.decks[deckIndex];
    deck.audio.pause();
    deck.audio.src = track.url;
    deck.audio.currentTime = startAt;
    this.settle(deck, faderVolume);
    deck.trim.gain.value = this.computeTrim(track.analysis);
    await playWithTimeout(deck.audio, PLAY_TIMEOUT_MS);
  }

  startMonitor() {
    if (this.monitorTimer) return;
    this.monitorTimer = window.setInterval(() => {
      this.revive();
      this.step();
      this.onProgress();
    }, TICK_MS);
  }

  // CHANGED: was the body of the monitor. Is it time to go on, and is there where to go.
  step() {
    if (!this.currentTrack || this.isTransitioning || this.resting) return;
    const { audio } = this.decks[this.activeDeckIndex];
    const { mixPoint, cueOut } = this.currentTrack.analysis;
    const over = Boolean(audio.error) || audio.ended || audio.currentTime >= cueOut;
    if (!over && audio.currentTime < mixPoint && this.leaving !== this.currentTrack.id) return;
    const next = this.getNextTrack();
    if (next) void this.transitionTo(next);
    else if (over) this.fallSilent();
  }

  // CHANGED: added. The last track is over: what follows its border in the file is not heard.
  fallSilent() {
    const last = this.currentTrack;
    this.empty(this.decks[this.activeDeckIndex]);
    this.currentTrack = null;
    this.leaving = null;
    this.onFinished(last);
  }

  // A media key, a headset or a device change pauses the sound by itself: take it up again,
  // at most once a second.
  revive() {
    if (!this.currentTrack || this.resting || performance.now() - this.revivedAt < 1000) return;
    // during a fade the incoming deck sounds too
    const sounding = this.transitionTimer ? this.decks : [this.decks[this.activeDeckIndex]];
    const paused = sounding.filter(({ audio }) => audio.paused && !audio.ended && !audio.error);
    const asleep = ["suspended", "interrupted"].includes(this.context.state);
    if (!paused.length && !asleep) return;
    this.revivedAt = performance.now();
    const failed = (error) => console.warn(`the sound is not taken up again: ${error.name}`);
    if (asleep) this.context.resume().catch(failed);
    for (const { audio } of paused) audio.play().catch(failed);
  }

  async transitionTo(nextTrack) {
    this.isTransitioning = true;
    this.incoming = nextTrack;
    const fromDeck = this.decks[this.activeDeckIndex];
    const toDeck = this.decks[1 - this.activeDeckIndex];

    try {
      await this.playOnDeck(1 - this.activeDeckIndex, nextTrack, nextTrack.analysis.cueIn, 0);
    } catch {
      if (this.closed) return;
      this.empty(toDeck);
      this.isTransitioning = false;
      this.incoming = null;
      this.onFailed(nextTrack);
      this.step(); // the following one, at once
      return;
    }
    if (this.closed) return;

    // CHANGED: the fade ends by the end of the sound that leaves; the donor went on over its silence
    const { analysis } = this.currentTrack;
    const left = fromDeck.audio.error || fromDeck.audio.ended ? 0 : analysis.cueOut - fromDeck.audio.currentTime;
    const duration = Math.max(0.05, Math.min(FADE_SECONDS, analysis.mixable, nextTrack.analysis.mixable, left));
    // CHANGED: the moment is taken after the wait for the file, not before it
    const now = this.context.currentTime;

    // Equal-power curve: both decks are around -3 dB at centre, avoiding the audible hole
    // created by linear/constant-sum crossfades on unrelated audio.
    const fadeOut = new Float32Array(CURVE_POINTS);
    const fadeIn = new Float32Array(CURVE_POINTS);
    for (let i = 0; i < CURVE_POINTS; i += 1) {
      const x = ((i / (CURVE_POINTS - 1)) * Math.PI) / 2;
      fadeOut[i] = Math.cos(x);
      fadeIn[i] = Math.sin(x);
    }
    fromDeck.gain.gain.cancelScheduledValues(now);
    toDeck.gain.gain.cancelScheduledValues(now);
    fromDeck.gain.gain.setValueCurveAtTime(fadeOut, now, duration);
    toDeck.gain.gain.setValueCurveAtTime(fadeIn, now, duration);

    // The low band swaps: two basslines must never coexist.
    toDeck.low.gain.setValueAtTime(BASS_CUT_DB, now);
    toDeck.low.gain.setValueAtTime(BASS_CUT_DB, now + duration * 0.45);
    toDeck.low.gain.linearRampToValueAtTime(0, now + duration);
    fromDeck.low.gain.setValueAtTime(0, now);
    fromDeck.low.gain.linearRampToValueAtTime(BASS_CUT_DB, now + duration * 0.55);

    this.transitionTimer = window.setTimeout(() => {
      this.transitionTimer = null;
      this.finalizeTransition();
    }, duration * 1000);
    this.onStarted(nextTrack);
  }

  // Swap decks once a transition reaches the incoming track.
  finalizeTransition() {
    this.empty(this.decks[this.activeDeckIndex]);
    this.activeDeckIndex = 1 - this.activeDeckIndex;
    this.settle(this.decks[this.activeDeckIndex], 1);
    if (this.leaving === this.currentTrack.id) this.leaving = null;
    this.currentTrack = this.incoming;
    this.incoming = null;
    this.isTransitioning = false;
    this.step(); // it may have to be left already
    this.onProgress();
  }
}

function clamp(value, min, max) {
  return Math.min(max, Math.max(min, value));
}

async function playWithTimeout(audio, timeoutMs) {
  let timeoutId = null;
  try {
    await Promise.race([
      audio.play(),
      new Promise((_, reject) => {
        timeoutId = window.setTimeout(() => reject(new Error("the browser did not start the file")), timeoutMs);
      })
    ]);
  } finally {
    window.clearTimeout(timeoutId);
  }
}
