// From aivis-one/DJMUXES@822ef83: show/skins/index.js
// The flies, the scenes, the looks that join one of each, and the one way to swap them on a running scene.
// Flies: colours?, mcColours?, beard? {dj, mc} (who wears one unasked), dress(fly) -> {objects, update?,
// setBeard?, materials? and lids? (handed to fly.dye)}.
// A scene: palette (the colours the club takes), room (what the glossy things reflect), lights() -> {objects,
// update?}, scenery?() -> {objects, update?}. Every scene has the same number and kind of lights.
import golden from "./golden.js";
import neon from "./neon.js";
import newYear, { newYear as newYearSet } from "./new-year.js";
import plain from "./plain.js";
import { SCENES } from "./scenes.js";

export { SCENES };
// the other colour sets of the New Year flies, and her open coat: chosen by name, as ?flies=new-year-b
export const FLIES = { "new-year": newYear, neon, golden, plain, "new-year-a": newYearSet("A"), "new-year-b": newYearSet("B"), "new-year-c": newYearSet("C"), "new-year-open": newYearSet("D") };

const look = (flies, scene) => ({
  flies,
  scene,
  get palette() {
    return SCENES[scene].palette;
  },
});
export const SKINS = { "new-year": look("new-year", "winter"), neon: look("neon", "neon-club"), golden: look("golden", "golden-hall"), plain: look("plain", "plain") };

// A command names one; an unknown name ("toString" too) is none.
const named = (table) => (name) => (typeof name === "string" && Object.hasOwn(table, name) ? table[name] : null);
export const skinOf = named(SKINS);
export const fliesOf = named(FLIES);
export const sceneOf = named(SCENES);

// scenery: false leaves the scene's stage things out (the fly's own demo page)
export function createSkins(scene, flies, { beard, scenery = true } = {}) {
  // What a name has made is made once, then only put on and taken off: nothing piles up over an
  // evening of switching, and nothing is built anew.
  const dressed = new Map(), built = new Map();
  let worn = [], stood = [];
  const beards = { dj: beard, mc: undefined }; // undefined: not asked, the flies' own choice
  let own = {};
  const wears = (role) => beards[role] ?? own[role] ?? false;
  const wear = () => {
    for (const part of worn) part.setBeard?.(wears(part.role));
  };
  const kept = (map, name, make) => {
    if (!map.has(name)) map.set(name, make().map((part) => ({ ...part, homes: part.objects.map((o) => o.parent ?? scene) })));
    return map.get(name);
  };
  const off = (parts) => parts.forEach((part) => part.objects.forEach((o) => o.removeFromParent()));
  const on = (parts) => parts.forEach((part) => part.objects.forEach((o, i) => part.homes[i].add(o)));
  const skins = {
    flies: null,
    scene: null,
    // the look that is on; null for a pair that no look joins
    get name() {
      return Object.keys(SKINS).find((n) => SKINS[n].flies === skins.flies && SKINS[n].scene === skins.scene) ?? null;
    },
    get palette() {
      return sceneOf(skins.scene)?.palette;
    },
    get beard() {
      return wears("dj");
    },
    // the DJ's beard as it was asked for; null: the flies' own choice
    get asked() {
      return beards.dj ?? null;
    },
    setFlies(name) {
      const set = fliesOf(name);
      if (!set) throw new Error(`no flies "${name}"`);
      off(worn);
      for (const fly of flies) fly.tint(fly.role === "mc" ? set.mcColours ?? set.colours : set.colours);
      worn = kept(dressed, name, () => flies.map((fly) => ({ ...set.dress(fly), role: fly.role })));
      on(worn);
      flies.forEach((fly, i) => fly.dye(worn[i].materials, worn[i].lids));
      own = set.beard ?? {};
      skins.flies = name;
      wear();
    },
    setScene(name) {
      const set = sceneOf(name);
      if (!set) throw new Error(`no scene "${name}"`);
      off(stood);
      stood = kept(built, name, () => [set.lights(), scenery && set.scenery?.()].filter(Boolean));
      on(stood);
      skins.scene = name;
    },
    setSkin(name) {
      const skin = skinOf(name);
      if (!skin) throw new Error(`no skin "${name}"`);
      skins.setFlies(skin.flies);
      skins.setScene(skin.scene);
    },
    next() {
      const names = Object.keys(SKINS);
      skins.setSkin(names[(names.indexOf(skins.name) + 1) % names.length]);
    },
    // who: "dj" or "mc"; left out, the DJ
    setBeard(on, who = "dj") {
      if (!Object.hasOwn(beards, who)) return;
      beards[who] = Boolean(on);
      wear();
    },
    update(dt, music) {
      for (const part of worn) part.update?.(dt, music);
      for (const part of stood) part.update?.(dt, music);
    },
  };
  return skins;
}
