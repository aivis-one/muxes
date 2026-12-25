// From aivis-one/DJMUXES@822ef83: show/midnight/clock.js
// The seconds of the midnight scene, counted from midnight. Pure arithmetic.
// CHANGED: when midnight is, the server says (src/screen/midnight.ts); the donor asked the laptop's own clock.
export const SOON = 300;  // the small countdown, from 23:55:00
export const COUNT = 10;  // the big digits
export const LEAD = 15;   // the scene takes the stage this long before midnight
export const FIRE = 60;   // no rocket goes up after this second
export const END = 75;    // the scene is over, 00:01:15
export const CLINK = 5;   // the glasses meet, once the year has risen off the flies
export const BACK_AT = 25; // the evening's music comes back

// how loud the evening's music is, 0 to 1, at second t of the scene
export function musicLevel(t) {
  if (t < -12) return 1;
  if (t < -10) return (-10 - t) / 2;
  if (t < BACK_AT) return 0;
  return Math.min(1, (t - BACK_AT) / 5);
}
