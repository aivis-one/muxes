// From aivis-one/DJMUXES@822ef83: show/midnight/sky.js
// The fireworks: fireworks-js on a flat canvas over the whole picture. Its own sounds are not used.
// CHANGED: a rocket that has come to its place waits for its turn to burst. The donor's burst as they come, and with the
// light of the club beside them the picture brightened four times in a second of the finale (measured, MX-13).
import { Fireworks } from "fireworks-js";

// mayBurst(): the turn of the light, one for the whole picture; all that wait burst on it together
export function createSky(screen, mayBurst, onBurst) {
  let canvas = null, fireworks = null;

  function make() {
    canvas = document.createElement("canvas");
    canvas.className = "mn-sky";
    screen.append(canvas);
    const made = new Fireworks(canvas, {
      particles: 90, explosion: 6, traceLength: 4, traceSpeed: 12, gravity: 1.2, friction: 0.97, opacity: 0.3,
      flickering: 20, acceleration: 1.04, decay: { min: 0.012, max: 0.022 }, brightness: { min: 55, max: 75 },
      lineWidth: { explosion: { min: 2.5, max: 5.5 }, trace: { min: 2.5, max: 4 } },
      rocketsPoint: { min: 8, max: 92 }, boundaries: { x: 80, y: 60 },
    });
    made.sound.play = () => {}; // the boom comes with the light, below
    const burst = made.initExplosion.bind(made);
    // one that waits stands among the explosions, unseen: so the library does not take the sky for empty
    made.initExplosion = (x, y, hue) => made.explosions.push({
      draw() {},
      update(done) {
        if (!mayBurst()) return;
        done();
        burst(x, y, hue);
        onBurst();
      },
    });
    return made;
  }

  return {
    launch(n) {
      if (document.hidden) return; // nothing is drawn there: the rockets would wait and burst all at once
      fireworks ??= make();
      fireworks.launch(n);
    },
    stop() {
      fireworks?.stop();
      canvas?.remove();
      fireworks = canvas = null;
    },
  };
}
