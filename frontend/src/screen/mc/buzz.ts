// From aivis-one/DJMUXES@822ef83: show/mc/buzz.js
// The voice of the fly: wings that follow the words of the bubble. All of it is made on the
// spot, there is no file. The music goes down under it by a gain of its own, after the limiter
// of the music: before it, the limiter would give back what was taken.

import type { WayOut } from '../show/audio/out.js'
import { VOICE, speak, speech } from '../show/mc/voices.js'

export const LONGEST_S = 7 // a long line is buzzed faster, not longer
export const DUCK_DB = -4
const LEAD_S = 0.12
const DOWN_S = 0.04
const UP_S = 0.15

export interface Buzz {
  say(text: string, way: WayOut): void
  hush(): void
}

export function createBuzz(): Buzz {
  let playing: { way: WayOut; stop(): void } | null = null

  function hush(): void {
    if (!playing) return
    const { way, stop } = playing
    playing = null
    stop()
    const now = way.context.currentTime
    way.music.gain.cancelScheduledValues(now)
    way.music.gain.setTargetAtTime(1, now, UP_S)
  }

  return {
    hush,
    say(text, way) {
      hush()
      const { context, music, all } = way
      const list = speech(text, VOICE, LONGEST_S)
      if (list.length === 0) return
      const now = context.currentTime
      const start = now + LEAD_S
      const { duration, stop } = speak(context, all, list, VOICE, start)
      playing = { way, stop: () => stop() }
      music.gain.cancelScheduledValues(now)
      music.gain.setTargetAtTime(10 ** (DUCK_DB / 20), now, DOWN_S)
      music.gain.setTargetAtTime(1, start + duration, UP_S)
    },
  }
}
