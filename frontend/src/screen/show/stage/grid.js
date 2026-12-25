// From aivis-one/DJMUXES@822ef83: show/stage/grid.js
// Where a track is in its own beat grid at its second `at`: seconds of the track, so a changed playback rate needs
// nothing. CHANGED: the grid is checked where it comes in (src/screen/form.ts); one that holds only in stretches of the
// track is none here, as with the donor.

// {beat, bar, phrase}, each {index, phase 0..1}; null without a grid
export function beatGrid(grid, at) {
  if (!grid || "entry" in grid) return null;
  const count = (origin, interval) => {
    const n = (at - origin) / interval;
    return { index: Math.floor(n), phase: n - Math.floor(n) };
  };
  return {
    beat: count(grid.firstBeat, grid.beatInterval),
    bar: count(grid.downbeat, grid.barInterval),
    phrase: count(grid.phraseAnchor, grid.phraseInterval),
  };
}
