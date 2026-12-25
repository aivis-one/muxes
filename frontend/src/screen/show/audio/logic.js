// From aivis-one/DJMUXES@822ef83: show/audio/logic.js
// Pure logic of the sound (no DOM, no audio).
// CHANGED: the beat grid, the trial length of a track and the list of what plays next are not taken; a track
// comes with its two borders, `from` and `to`.

export const PLAY_SECONDS = 100; // a track is left this long after its start
export const FADE_SECONDS = 8;

// a name as people read it
export const cleanName = (name) => name.replace(/_+/g, " ").replace(/\s+/g, " ").trim();

// The player's analysis of a track that sounds from its second `from` to its second `to`.
export function analysisFor({ from, to, loudness }) {
  const playable = to - from;
  let fade = FADE_SECONDS;
  let mixPoint = from + PLAY_SECONDS;
  if (playable < PLAY_SECONDS + FADE_SECONDS) {
    // a short track plays to its end; a very short one gives at most half of itself to a fade
    fade = Math.min(FADE_SECONDS, playable / 2);
    mixPoint = to - fade;
  }
  return { cueIn: from, cueOut: to, loudnessLufs: loudness, mixPoint, mixable: fade };
}
