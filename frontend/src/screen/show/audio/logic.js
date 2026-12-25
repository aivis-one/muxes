// From aivis-one/DJMUXES@822ef83: show/audio/logic.js
// Pure logic of the sound (no DOM, no audio).
// CHANGED: the trial length of a track and the list of what plays next are not taken; a track comes with its two
// borders, `from` and `to`, and with its beat grid or without.

export const PLAY_SECONDS = 100; // a track is left this long after its start
export const FADE_SECONDS = 8;

export const MATCH_TOLERANCE = 0.06; // tempos further apart keep the plain fade
export const MIX_BEATS = 32;         // the overlap of two matched tracks
export const PREROLL_BEATS = 8;      // the incoming deck runs unheard this long, to lock its beat
export const LEAST_PREROLL = 2;      // s: CHANGED, where its file has less before the border it is entered on
const ENTRY_WITHIN = 90;             // s after its beginning: a later place to enter on is not taken
const EXIT_AFTER = [60, 115];        // s after its start: CHANGED, between these a track is left on the beat
// CHANGED: the interval of a beat comes rounded to a millionth of a second, and a pair of just 6 % has to go in
const ROUNDING = 1e-5;

// a name as people read it
export const cleanName = (name) => name.replace(/_+/g, " ").replace(/\s+/g, " ").trim();

// The player's analysis of a track that sounds from its second `from` to its second `to`.
export function analysisFor({ from, to, loudness, grid = null }) {
  const playable = to - from;
  let fade = FADE_SECONDS;
  let mixPoint = from + PLAY_SECONDS;
  if (playable < PLAY_SECONDS + FADE_SECONDS) {
    // a short track plays to its end; a very short one gives at most half of itself to a fade
    fade = Math.min(FADE_SECONDS, playable / 2);
    mixPoint = to - fade;
  }
  return { cueIn: from, cueOut: to, loudnessLufs: loudness, grid, mixPoint, mixable: fade };
}

// A track that was mixed in at `from`, not at its beginning, still gets its full time.
export const startingAt = ({ cueOut, loudnessLufs, grid }, from) =>
  analysisFor({ from, to: cueOut, loudness: loudnessLufs, grid });

// The grid a track is entered ("entry") or left ("exit") by, with the borders for it; null where it is unsure.
function gridSide({ grid }, side) {
  const piece = grid && ("entry" in grid ? grid[side] : grid);
  const borders = piece?.[side === "entry" ? "inBorders" : "outBorders"];
  return borders?.length ? { beat: piece.beatInterval, borders } : null;
}

// The second a track is entered at on the beat, whatever it is mixed with; undefined where it has none. CHANGED: the
// donor took a border that has no room before it for the preroll, and the two tracks were seconds apart.
export function entryOf(analysis) {
  const into = gridSide(analysis, "entry");
  const { cueIn, cueOut } = analysis;
  if (!into || cueOut - cueIn < PLAY_SECONDS) return undefined;
  const least = Math.max(cueIn - 0.1, LEAST_PREROLL * (1 + MATCH_TOLERANCE));
  return into.borders.find((b) => b >= least && b <= cueIn + ENTRY_WITHIN && b + 2 * MIX_BEATS * into.beat <= cueOut);
}

// How `from`, sounding since its second `cueIn` and now at `position`, is mixed on the beat into `to`; null where that
// cannot be done, which leaves the plain fade. CHANGED: the outgoing track keeps its tempo and the incoming one takes
// all of the difference: Chrome moves the beats of a stretched track by up to 15 ms, and of two stretched ones by twice
// that. So a second of the outgoing track is a second of the clock.
export function beatPlan(from, to, position) {
  const out = gridSide(from, "exit");
  const into = gridSide(to, "entry");
  const entryAt = entryOf(to);
  if (!out || entryAt === undefined || from.cueOut - from.cueIn < PLAY_SECONDS) return null;
  let rate = into.beat / out.beat; // the outgoing tempo over the incoming one; half and double count as one
  while (rate > 1.41) rate /= 2;
  while (rate < 0.71) rate *= 2;
  if (Math.abs(rate - 1) > MATCH_TOLERANCE + ROUNDING) return null;
  const length = MIX_BEATS * out.beat;
  if (entryAt + 2 * length * rate > to.cueOut) return null;
  const preroll = Math.min(PREROLL_BEATS * out.beat, entryAt / rate);

  const wanted = from.cueIn + PLAY_SECONDS - length; // the overlap ends when the track's time is up
  const [least, most] = EXIT_AFTER.map((seconds) => from.cueIn + seconds);
  let exitAt;
  for (const b of out.borders) {
    if (b < Math.max(least, position + preroll + 1.5) || b > most || b + length > from.cueOut) continue;
    if (exitAt === undefined || Math.abs(b - wanted) < Math.abs(exitAt - wanted)) exitAt = b;
  }
  return exitAt === undefined ? null : { exitAt, entryAt, length, preroll, rate };
}

// KNOWN CEILING, acknowledged by design (card MX-23).
// The time a stretched <audio> tells is not that of its sound: Chrome plays it ahead, by 0 to 30 ms that change from
// beat to beat. Here is the middle of that, seconds, measured in Chrome 159 at the output: with it the beats of two
// tracks are within about 15 ms, without it within about 30, as the donor's are.
// When to look again: the probe of the beats in CI says that they are further apart than they were.
// Then: measure the two numbers again. Rejected: an AudioBufferSourceNode, exact, but a track of four minutes takes
// 92 MB decoded, and a stretch that keeps the pitch would be a program of our own.
const aheadOf = (rate) => (rate === 1 ? 0 : rate < 1 ? 0.016 : 0.011);

// How far the incoming deck is ahead of the outgoing one, s of the clock (negative: behind).
export const phaseError = (plan, fromPosition, toPosition) =>
  (toPosition - plan.entryAt) / plan.rate - (fromPosition - plan.exitAt) + aheadOf(plan.rate);

// The playback rate that takes that error out within about PHASE_SECONDS, bent by `most` at the most.
const PHASE_SECONDS = 0.6;
export const correctedRate = (plan, error, most) =>
  plan.rate * (1 - Math.max(-most, Math.min(most, error / PHASE_SECONDS)));
