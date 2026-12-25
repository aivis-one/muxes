// From aivis-one/DJMUXES@822ef83: show/midnight/scene.js
// The midnight scene: one position in time drives digits, fireworks, sound, flies and music.
// Everything it acts on is handed in, so it is tested without a page.
// CHANGED: the time is handed in too, second by second, and what year is shown is remembered by the page alone: where
// the scene is follows from the time, so a page loaded again needs no memory. His song and the MC's bubble are not taken.
import { BACK_AT, CLINK, COUNT, END, FIRE, LEAD, SOON, musicLevel } from "./clock.js";

const BACK = 5; // seconds the clock may step back before the scene is dropped

// parts: view {soon(seconds|null), update(t, year), remove()}, sky {launch(n), stop()},
// sound {tick(n), midnight(), clink(), stop()}, music {level(0..1), rest(on)}, cheer {step(t), stop()}
export function createScene({ view, sky, sound, music, cheer, log }) {
  let run = null;
  const shown = new Set(); // the years that were played here

  const attempt = (act) => {
    try {
      act();
    } catch (error) {
      log(error);
    }
  };

  function begin(year, real) {
    run = { year, real, t: -Infinity, rested: false, digit: null, struck: false, clinked: false, launch: 0.4, failed: new Set() };
    attempt(() => view.soon(null));
  }

  // a part that fails is left out from then on; the others go on: midnight comes once a year
  function part(name, act) {
    if (run.failed.has(name)) return;
    try {
      act();
    } catch (error) {
      run.failed.add(name);
      log(error);
    }
  }

  // whatever happened, the music comes first; each part is put away even if another fails
  function end(completed) {
    const over = run;
    if (!over) return;
    run = null;
    attempt(() => music.level(1));
    attempt(() => music.rest(false));
    for (const part of [view.remove, sky.stop, sound.stop, cheer.stop]) attempt(part);
    if (completed && over.real) shown.add(over.year);
  }

  function play(raw) {
    if (raw < run.t - BACK) return end(false); // the clock went back: the real midnight is still to come
    const t = (run.t = Math.max(run.t, raw));
    if (t >= END) return end(true);

    part("level", () => music.level(musicLevel(t)));
    if (t >= -COUNT && t < BACK_AT) {
      part("rest", () => music.rest(true)); // every time: a track may start meanwhile
      run.rested = true;
    } else if (run.rested) {
      run.rested = false;
      attempt(() => music.rest(false));
    }
    if (t >= -COUNT && t < 0) {
      const digit = Math.ceil(-t);
      if (digit !== run.digit) part("tick", () => sound.tick((run.digit = digit)));
    }
    if (!run.struck && t >= 0.4) {
      run.struck = true;
      if (t < 4) part("bell", sound.midnight); // a late waker gets no bell out of its time
    }
    if (t >= run.launch && t < FIRE) {
      // never two volleys within a third of a second
      const finale = t >= 50;
      part("sky", () => sky.launch(t < 1 ? 6 : finale ? 2 : t < 8 ? 3 : 1 + (Math.floor(t) % 2)));
      run.launch = t + (finale ? 0.4 : t < 20 ? 0.6 : 0.9);
    }
    part("view", () => view.update(t, run.year));
    if (!run.clinked && t >= CLINK) {
      run.clinked = true;
      if (t < CLINK + 1) part("clink", () => sound.clink());
    }
    part("cheer", () => cheer.step(t));
  }

  return {
    // t: seconds from the midnight of `year`, null when none is known; trial: where the rehearsal is, null without one.
    // Ten times a second.
    step(t, year, trial) {
      if (t !== null && t >= -LEAD && t < END && !shown.has(year) && !run?.real) {
        end(false); // a trial gives way to the real one
        begin(year, true);
      }
      if (run && !run.real && trial === null) end(false);
      if (!run) return attempt(() => view.soon(t !== null && t >= -SOON && t < -LEAD && !shown.has(year) ? -t : null));
      try {
        // the midnight that has begun is played out, though the server names another one meanwhile
        play(run.real ? t : trial);
      } catch (error) {
        log(error);
        end(true); // not again and again: the evening goes on
      }
    },
    // the whole scene as if it were 23:59:45, any day
    rehearse(year) {
      if (run) return false;
      begin(year, false);
      return true;
    },
    close: () => end(false),
    get running() {
      return !!run;
    },
    // where it is, null when it is not on
    get second() {
      return run && run.t;
    },
    get real() {
      return !!run?.real;
    },
  };
}
