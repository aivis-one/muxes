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
// A pair with sure beat grids and near tempos is mixed on the beat (followBeat and what is under it; the plan is of
// logic.js), any other pair by the plain fade.
//
// CHANGED: the hand controls, the meters and the bands that never moved without them (middle, highs) are not taken. A
// track sounds to its `cueOut` and no further: what the element says of the file's length is wrong for AAC, and for MP3
// with no Xing header. The mix on the beat differs from the donor's: until the overlap begins the outgoing deck knows
// nothing of it, so whatever changes before that only lets the other deck go; and what the overlap does to the volume
// and the bass is planned at once in the time of the sound, so slow timers do not tear it.

import { FADE_SECONDS, beatPlan, correctedRate, phaseError, startingAt } from "./logic.js";
import { createWayOut } from "./out.js";

const CURVE_POINTS = 64;
const TICK_MS = 160;
const LOW_FREQ = 150;             // lowshelf — kick/bass
const BASS_CUT_DB = -26;          // deep low cut (bass swap)
const PLAYBACK_TARGET_LUFS = -14; // every track is trimmed toward this loudness
const MAX_BOOST_DB = 12;          // how far a quiet track may be raised (limiter catches peaks)
const PLAY_TIMEOUT_MS = 8000;
const PREPARE_SECONDS = 25;       // the next deck is loaded and sought this long before the overlap
const GLIDE_SECONDS = 12;         // after it the new deck comes back to its own tempo this slowly
const GLIDE_TICK_MS = 100;
const MIX_TICK_MS = 30;
const PREROLL_BEND = 0.08;        // unheard, the incoming deck may be bent this much to find the beat
const OVERLAP_BEND = 0.015;       // heard, only this much
const DRIFT = [0.004, 0.012];     // s: heard, it is bent only when it is off by the second, until it is within the first
const OFF_BEAT = 0.04;            // s: further apart than this no overlap begins
const TORN = 0.15;                // s: and one that comes so far apart, after a sleep of the laptop, is cut short
const CUT_SECONDS = 2;
const PLAN_AHEAD = 0.2;           // s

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
    this.pair = null;            // {key, plan}: what the plan is for this track and the next one
    this.ahead = null;           // {next, plan, ...}: the next track on the other deck, unheard yet
    this.mix = null;             // {plan, ...}: the overlap on the beat that runs
  }

  // 0 to 1: how loud the whole evening is.
  fadeMusic(value) {
    if (value === this.level) return;
    this.level = value;
    this.fader?.gain.setTargetAtTime(value, this.context.currentTime, 0.05);
  }

  // The sounding decks wait, then go on from where they were. Meanwhile nothing begins and nothing goes over; a transition
  // that has begun comes to its end unheard. Said again and again while it lasts. One on the beat ends there: it goes by
  // the outgoing deck, which stands.
  rest(on) {
    const woken = this.resting && !on;
    this.resting = on;
    if (on) {
      this.dropAhead();
      if (this.mix) this.finalizeTransition();
      for (const deck of this.decks) this.setRate(deck, 1);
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
    if (this.mix) this.cutShort();
    this.step();
  }

  // CHANGED: added. What people hear, and where it is: in a transition, the track that comes.
  get sounding() {
    if (!this.currentTrack) return null;
    const [track, index] = this.transitionTimer
      ? [this.incoming, 1 - this.activeDeckIndex]
      : [this.currentTrack, this.activeDeckIndex];
    const from = this.mix ? this.mix.plan.entryAt : track.analysis.cueIn; // the second it sounds from
    return { id: track.id, position: this.decks[index].audio.currentTime, from };
  }

  // CHANGED: added. Where a voice may join the music, while there is sound at all.
  get way() {
    return this.context?.state === "running" ? this.out : null;
  }

  get position() {
    return this.currentTrack ? this.decks[this.activeDeckIndex].audio.currentTime : 0;
  }

  // where the playing track will be left, a second of it
  get leavesAt() {
    return this.pair?.plan?.exitAt ?? this.currentTrack?.analysis.mixPoint ?? 0;
  }

  close() {
    this.closed = true;
    this.dropAhead();
    this.endMix();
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

    const deck = { audio, low, trim, gain, rate: 1, glideTimer: null };
    audio.addEventListener("ended", () => this.step());
    audio.addEventListener("error", () => this.handleDeckError(deck));
    return deck;
  }

  handleDeckError(deck) {
    if (!this.currentTrack) return; // the first track of all: start() has the refusal of play()
    const active = this.decks[this.activeDeckIndex];
    if (this.ahead && deck !== active) {
      this.giveUpBeat(); // the plain fade tries the file again, and says so if it does not play
    } else if (this.transitionTimer) {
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
    this.endMix();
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
    this.setRate(deck, 1);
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
    this.load(deck, track, startAt, faderVolume, 1);
    await playWithTimeout(deck.audio, PLAY_TIMEOUT_MS);
  }

  load(deck, track, startAt, faderVolume, rate) {
    deck.audio.pause();
    deck.audio.src = track.url;
    this.setRate(deck, rate); // after the file: a new one takes the rate back to 1
    deck.audio.currentTime = startAt;
    this.settle(deck, faderVolume);
    deck.trim.gain.value = this.computeTrim(track.analysis);
  }

  // The tempo without the pitch, for an element keeps that by itself.
  setRate(deck, rate) {
    window.clearInterval(deck.glideTimer);
    deck.glideTimer = null;
    deck.rate = rate;
    if (deck.audio.playbackRate !== rate) deck.audio.playbackRate = rate;
  }

  // Step a deck back to its own tempo (playbackRate is not an AudioParam, so a timer does it).
  glideBack(deck) {
    const { rate } = deck;
    if (rate === 1) return;
    const began = performance.now();
    this.setRate(deck, rate); // without the last correction of the beat
    deck.glideTimer = window.setInterval(() => {
      const t = (performance.now() - began) / 1000 / GLIDE_SECONDS;
      if (t >= 1) this.setRate(deck, 1);
      else deck.audio.playbackRate = deck.rate = rate + (1 - rate) * t;
    }, GLIDE_TICK_MS);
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
    const now = over || this.leaving === this.currentTrack.id;
    const next = this.getNextTrack();
    if (now) this.dropAhead();
    else if (this.followBeat(next)) return;
    if (!now && audio.currentTime < mixPoint) return;
    if (next) void this.transitionTo(next);
    else if (over) this.fallSilent();
  }

  // Called while one track plays: loads the next one ahead and lets it run in. True while a mix on the beat is ahead, so
  // the plain fade keeps off.
  followBeat(next) {
    const deck = this.decks[this.activeDeckIndex];
    const key = next && `${this.currentTrack.id} ${next.id} ${next.url}`; // the url: another file has another grid
    if (this.pair?.key !== key) {
      this.dropAhead();
      this.pair = next && {
        key,
        plan: beatPlan(this.currentTrack.analysis, next.analysis, deck.audio.currentTime),
      };
    }
    const plan = this.pair?.plan;
    if (!plan) return false;
    const remaining = plan.exitAt - deck.audio.currentTime;
    if (!this.ahead && remaining <= PREPARE_SECONDS) this.prepare(next, plan);
    if (this.ahead && !this.ahead.timer && remaining <= plan.preroll) {
      const { audio } = this.decks[1 - this.activeDeckIndex];
      // still coming from its own tempo, or the file is not there: the beat is let be a little before its time
      if (deck.rate === 1 && !audio.seeking && audio.readyState >= 3) this.runIn(this.ahead);
      else if (remaining < 1) this.giveUpBeat();
    }
    return Boolean(this.pair.plan);
  }

  // The other deck takes the next track and waits, silent, where it will run from.
  prepare(next, plan) {
    const deck = this.decks[1 - this.activeDeckIndex];
    this.ahead = { next, plan, timer: null, error: null };
    this.load(deck, next, Math.max(0, plan.entryAt - plan.preroll * plan.rate), 0, plan.rate);
    deck.low.gain.value = BASS_CUT_DB; // the bass is the outgoing track's until the middle
  }

  dropAhead() {
    if (!this.ahead) return;
    window.clearInterval(this.ahead.timer);
    this.ahead = null;
    this.empty(this.decks[1 - this.activeDeckIndex]);
  }

  // This pair fades plainly.
  giveUpBeat() {
    this.dropAhead();
    if (this.pair) this.pair.plan = null;
  }

  // The incoming deck starts, unheard, and is held on the beat until the overlap.
  runIn(ahead) {
    const { plan } = ahead;
    const from = this.decks[this.activeDeckIndex].audio;
    const to = this.decks[1 - this.activeDeckIndex].audio;
    // where the outgoing beat is now, not where it was when the deck was loaded
    const wanted = Math.max(0, plan.entryAt + (from.currentTime - plan.exitAt) * plan.rate);
    if (Math.abs(to.currentTime - wanted) > 0.05) to.currentTime = wanted;
    ahead.timer = window.setInterval(() => {
      const remaining = plan.exitAt - from.currentTime;
      if (remaining > PLAN_AHEAD) this.hold(ahead, PREROLL_BEND);
      else if (remaining < -CUT_SECONDS || from.paused || to.paused || !(Math.abs(ahead.error ?? 1) < OFF_BEAT)) this.giveUpBeat();
      else this.beginMix(ahead, remaining);
    }, MIX_TICK_MS);
    playWithTimeout(to, PLAY_TIMEOUT_MS).catch(() => {
      if (this.ahead === ahead) this.giveUpBeat();
    });
  }

  // Bends the incoming deck to the beat of the outgoing one.
  hold(mix, bend) {
    const { plan } = mix;
    const from = this.decks[this.activeDeckIndex].audio;
    const to = this.decks[1 - this.activeDeckIndex].audio;
    if (from.paused || to.paused) return;
    // the time an element tells trembles by some milliseconds
    const error = phaseError(plan, from.currentTime, to.currentTime);
    mix.error = mix.error === null || Math.abs(error - mix.error) > TORN ? error : mix.error + (error - mix.error) * 0.15;
    const rate = bend ? correctedRate(plan, mix.error, bend) : plan.rate;
    if (Math.abs(to.playbackRate - rate) > (bend ? 0.001 : 0)) to.playbackRate = rate;
  }

  // The overlap: from here on the next track sounds.
  beginMix({ next, plan, timer, error }, remaining) {
    window.clearInterval(timer);
    this.ahead = null;
    this.isTransitioning = true;
    this.incoming = next;
    const from = this.decks[this.activeDeckIndex];
    const to = this.decks[1 - this.activeDeckIndex];
    to.audio.playbackRate = plan.rate;
    const now = this.context.currentTime;
    const duration = plan.length + Math.min(0, remaining);
    const at = now + Math.max(0, remaining);
    this.crossfade(from, to, at, duration);
    // the downbeat in the middle: the bass changes hands
    const middle = at + duration - plan.length / 2;
    from.low.gain.setTargetAtTime(BASS_CUT_DB, middle, 0.008);
    to.low.gain.setTargetAtTime(0, middle, 0.008);
    this.mix = { plan, error, bent: false, cut: false };
    this.mix.timer = window.setInterval(() => this.mixStep(), MIX_TICK_MS);
    this.endAfter(at - now + duration);
    this.onStarted(next);
  }

  mixStep() {
    const { mix } = this;
    const off = Math.abs(mix.error);
    mix.bent = off > (mix.bent ? DRIFT[0] : DRIFT[1]);
    this.hold(mix, mix.bent ? OVERLAP_BEND : 0);
    if (Math.abs(mix.error) > TORN) this.cutShort();
  }

  // The rest of the overlap in two seconds: the incoming track has to be left, or they beat apart.
  cutShort() {
    if (this.mix.cut) return;
    this.mix.cut = true;
    const now = this.context.currentTime;
    if (this.mix.endsAt - now <= CUT_SECONDS) return;
    const out = this.decks[this.activeDeckIndex];
    const into = this.decks[1 - this.activeDeckIndex];
    for (const [param, value] of [[out.gain.gain, 0], [into.gain.gain, 1], [out.low.gain, BASS_CUT_DB], [into.low.gain, 0]]) {
      const { value: from } = param;
      param.cancelScheduledValues(now);
      param.setValueAtTime(from, now);
      param.linearRampToValueAtTime(value, now + CUT_SECONDS);
    }
    window.clearTimeout(this.transitionTimer);
    this.endAfter(CUT_SECONDS);
  }

  endAfter(seconds) {
    if (this.mix) this.mix.endsAt = this.context.currentTime + seconds;
    this.transitionTimer = window.setTimeout(() => this.finalizeTransition(), seconds * 1000);
  }

  endMix() {
    window.clearInterval(this.mix?.timer);
    this.mix = null;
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
    // during a fade the incoming deck sounds too, and before one on the beat it runs unheard
    const sounding = this.transitionTimer || this.ahead?.timer ? this.decks : [this.decks[this.activeDeckIndex]];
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
    this.crossfade(fromDeck, toDeck, now, duration);

    // The low band swaps: two basslines must never coexist.
    toDeck.low.gain.setValueAtTime(BASS_CUT_DB, now);
    toDeck.low.gain.setValueAtTime(BASS_CUT_DB, now + duration * 0.45);
    toDeck.low.gain.linearRampToValueAtTime(0, now + duration);
    fromDeck.low.gain.setValueAtTime(0, now);
    fromDeck.low.gain.linearRampToValueAtTime(BASS_CUT_DB, now + duration * 0.55);

    this.endAfter(duration);
    this.onStarted(nextTrack);
  }

  // Equal-power curve: both decks are around -3 dB at centre, avoiding the audible hole
  // created by linear/constant-sum crossfades on unrelated audio.
  crossfade(fromDeck, toDeck, at, duration) {
    const fadeOut = new Float32Array(CURVE_POINTS);
    const fadeIn = new Float32Array(CURVE_POINTS);
    for (let i = 0; i < CURVE_POINTS; i += 1) {
      const x = ((i / (CURVE_POINTS - 1)) * Math.PI) / 2;
      fadeOut[i] = Math.cos(x);
      fadeIn[i] = Math.sin(x);
    }
    fromDeck.gain.gain.cancelScheduledValues(at);
    toDeck.gain.gain.cancelScheduledValues(at);
    fromDeck.gain.gain.setValueCurveAtTime(fadeOut, at, duration);
    toDeck.gain.gain.setValueCurveAtTime(fadeIn, at, duration);
  }

  // Swap decks once a transition reaches the incoming track.
  finalizeTransition() {
    window.clearTimeout(this.transitionTimer);
    this.transitionTimer = null;
    const plan = this.mix?.plan;
    this.endMix();
    this.pair = null;
    this.empty(this.decks[this.activeDeckIndex]);
    this.activeDeckIndex = 1 - this.activeDeckIndex;
    this.settle(this.decks[this.activeDeckIndex], 1);
    if (this.leaving === this.currentTrack.id) this.leaving = null;
    this.currentTrack = plan
      ? { ...this.incoming, analysis: startingAt(this.incoming.analysis, plan.entryAt) }
      : this.incoming;
    this.incoming = null;
    this.glideBack(this.decks[this.activeDeckIndex]);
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
