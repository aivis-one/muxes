// From aivis-one/DJMUXES@822ef83: show/midnight/flies.js
// The flies celebrate: for the scene each fly's update and hand targets are laid over, then taken off.
// CHANGED: his song is not taken, so nobody dances on for it.
// In the last seconds each takes a glass, at zero they turn to each other, clink, drink and cheer.
import * as THREE from "three";
import { createSimulated } from "../fly/beat.js";
import { CLINK } from "./clock.js";
import { BOWL, RADIUS, createGlass, createSpark, free } from "./glasses.js";

export const TAKE = -5;     // the glasses appear
export const AWAY = 23;     // and are gone
const TURN = 0.8;           // of the whole way to face each other: the faces stay in sight
const APART = 1.5;          // how far each stands from the place where the glasses meet
const MEET = { y: 2.6, z: 0.5 };
const GRIP = 0.13;          // the stem in the fist, along the hand

// where the glass is at second t, one pose flowing into the next
const POSES = [[TAKE, "chest"], [0, "chest"], [1.2, "high"], [3.2, "high"], [4.2, "back"], [4.6, "back"], [CLINK, "clink"],
  [CLINK + 0.3, "clink"], [CLINK + 0.7, "off"], [6.2, "off"], [7, "drink"], [8.8, "drink"], [10.8, "high"]];

const ramp = (t, from, to) => THREE.MathUtils.smoothstep(t, from, to);
const UP = new THREE.Vector3(0, 1, 0);

export function createCheer(flies, log) {
  let worn = null, spark = null, want = 0, at = 0, time = 0, broken = false;

  function wear() {
    const beat = createSimulated(128);
    let music = beat(0);
    const places = flies.map((fly) => fly.group.getWorldPosition(new THREE.Vector3()));
    const middle = places[0].clone().add(places[1] ?? places[0]).multiplyScalar(0.5);
    const meet = new THREE.Vector3(middle.x, MEET.y, middle.z + MEET.z);
    worn = [];
    flies.forEach((fly, i) => {
      const hand = new THREE.Vector3(), elbow = new THREE.Vector3(), bowl = new THREE.Vector3(), point = new THREE.Vector3();
      const up = new THREE.Vector3(), lean = new THREE.Vector3(), upright = new THREE.Quaternion();
      const home = fly.group.position.clone(), yaw = fly.group.rotation.y;
      const parent = fly.group.parent;
      // the way to the other fly; two on one spot have nowhere to turn
      const way = middle.clone().sub(places[i]).setY(0);
      const far = way.length();
      if (far > 0.1) way.divideScalar(far);
      else way.set(0, 0, 0);
      const stood = places[i].clone().addScaledVector(way, Math.max(0, far - APART));
      const near = parent ? parent.worldToLocal(stood) : stood;
      let turned = far > 0.1 ? Math.atan2(way.x, way.z) - (parent?.rotation.y ?? 0) - yaw : 0;
      turned = Math.atan2(Math.sin(turned), Math.cos(turned)) * TURN;

      // the DJ takes his glass in the right hand; hers holds the microphone, so the MC takes the left
      const side = fly.role === "mc" ? 1 : -1;
      const fist = side < 0 ? fly.anchors.handR : fly.anchors.handL;
      fly.grip(fist, true);
      const glass = createGlass();
      glass.position.y = GRIP;
      glass.visible = false;
      fist.add(glass);

      // a pose -> the middle of the bowl in the fly's own space, and which way the glass leans
      const pose = (name, out) => {
        lean.set(0, 0, 0);
        if (name === "chest") return out.set(side * 0.55, 2.15, 1.05);
        if (name === "drink") {
          lean.set(-side * 0.35, 0, -0.65); // beside the snout on the side the audience sees, or it hides
          return fly.mouth(out).add(point.set(side * 0.34, 0.04, 0.3));
        }
        if (name === "high") return out.set(side * 0.9, 3.15, 0.8);
        // the other three are places in the room
        const short = name === "back" ? 0.5 : name === "off" ? 0.22 : RADIUS * 0.95;
        fly.group.worldToLocal(out.copy(meet).addScaledVector(way, -short));
        fly.group.worldToLocal(lean.copy(meet)).sub(out).setY(0).normalize().multiplyScalar(0.3);
        return out;
      };
      const leanA = new THREE.Vector3(), spot = new THREE.Vector3();
      function aim(t) {
        let n = POSES.findIndex(([from]) => from > t);
        if (n < 0) n = POSES.length;
        const [from, a] = POSES[Math.max(0, n - 1)], [to, b] = POSES[Math.min(n, POSES.length - 1)];
        const k = to > from ? ramp(t, from, to) : 0;
        pose(a, spot);
        leanA.copy(lean);
        pose(b, bowl).lerpVectors(spot, bowl, k);
        up.copy(leanA).lerp(lean, k).add(UP).normalize();
        upright.setFromUnitVectors(UP, up);
      }

      let k = 0, hold = 0, drawn = false;
      const off = () => {
        delete fly.update;
        delete fly.handTargets;
        fly.group.position.copy(home);
        fly.group.rotation.y = yaw;
        fly.grip(fist);
        free(glass);
      };
      worn.push({ off, glass, way });

      fly.update = function (dt, real) {
        // this runs in the stage's frame: an error here would stop the whole picture, so it ends the act
        try {
          k += (want - k) * Math.min(1, dt * 7);
          if (i === 0) {
            music = beat(dt);
            // the scene's own time between the clock's ten steps a second
            time = Math.min(at + 0.15, Math.max(at, time + dt));
          }
          const t = time;
          const turn = ramp(t, 0.3, 2.8) - ramp(t, 9.4, 11.4);
          hold = ramp(t, TAKE, TAKE + 0.8) * (1 - ramp(t, AWAY - 0.7, AWAY));
          const still = ramp(t, 3.2, 4) - ramp(t, 10.5, 11.5); // nobody hops while glasses meet
          this.group.position.lerpVectors(home, near, turn);
          this.group.position.y = home.y + k * (1 - still) * 0.35 * Math.abs(Math.sin(this.time * Math.PI * 2 + i * 1.3));
          this.group.rotation.y = yaw + turned * turn;
          this.group.updateWorldMatrix(true, false);
          aim(t);
          // the evening's music is silent meanwhile: without this they would sit and clean their legs
          Object.getPrototypeOf(this).update.call(this, dt, music);
          // drawn once, a hundredth of its size, before the countdown: its shaders take a tenth of a second to build
          glass.visible = hold > 0.01 || !drawn;
          drawn = true;
          // the glass is its own size, however large the hand that holds it
          glass.scale.setScalar(Math.max(0.01, hold / fist.scale.x));
          glass.quaternion.copy(fist.quaternion).invert().multiply(upright);
          glass.position.set(0, GRIP / fist.scale.y, 0);
        } catch (error) {
          log(error);
          undress();
          broken = true;
        }
      };
      fly.handTargets = function (s, p, t, down, target, pole) {
        Object.getPrototypeOf(this).handTargets.call(this, s, p, t, down, target, pole);
        const wave = Math.sin(t * 9 + i * 2);
        target.lerp(hand.set(s * 1.32 + wave * 0.2, 3.0 + Math.sin(t * 13 + s) * 0.12, 0.45), k);
        pole.lerp(elbow.set(s, -0.35, -0.1), k);
        if (s !== side) return;
        // the wrist goes where it puts the bowl on its place, the glass in the fist as it was a frame ago
        point.set(0, GRIP, 0).applyQuaternion(fist.quaternion).add(spot.set(0, BOWL, 0).applyQuaternion(upright));
        target.lerp(hand.copy(bowl).sub(point), hold);
        pole.lerp(elbow.set(s, -0.6, -0.1), hold);
      };
    });
    spark = createSpark();
    const stage = flies[0].group.parent?.parent ?? flies[0].group.parent ?? flies[0].group;
    spark.position.copy(stage.worldToLocal(meet.clone()));
    spark.position.y += 0.05;
    stage.add(spark);
  }

  // each thing is put away even if another fails
  function undress() {
    for (const act of [...(worn ?? []).map(({ off }) => off), () => spark && free(spark)]) {
      try {
        act();
      } catch (error) {
        log(error);
      }
    }
    worn = spark = null;
    want = 0;
  }

  function stop() {
    undress();
    broken = false;
  }

  return {
    step(t) {
      if (t < -12 || t >= 28) return stop();
      if (broken) return;
      try {
        if (!worn) {
          at = time = t;
          wear();
        }
        at = t;
        if (t < time - 0.3) time = t;
        want = t >= 0.4 && t < 25 ? 1 : 0;
        const since = t - CLINK;
        spark.visible = since >= 0 && since < 0.8 && worn.some(({ way }) => way.lengthSq() > 0);
        if (spark.visible) {
          spark.scale.setScalar(0.5 + since * 1.6);
          spark.children[0].material.opacity = Math.min(1, 2 - since / 0.4);
        }
        if (t >= AWAY) worn.forEach(({ glass }) => glass.parent && free(glass));
      } catch (error) {
        undress();
        throw error; // the scene notes it and leaves the flies out
      }
    },
    stop,
  };
}
