// When the fly speaks, and which words it takes. No picture and no sound here: the time, the
// chance and the memory come from outside.
//
// The words are chosen by the screen, for it alone knows what it has said, and it has all of
// them with no network. It speaks of what is heard and of what is next at that very moment; a
// bubble with a name that is not so any more goes away at once.

import type { Heard } from '../evening'
import { choose, type Chosen, type Phrases, type Section } from './phrases'

export const APART_S = 15 // from one line to the next, and longer than any bubble stays
export const GAP_S = [35, 45] as const
export const LATE_S = 30 // a track announced later than that is no news
const NEAR_MS = 20 * 60_000
const AFTER_MS = 6 * 3_600_000
const TONES = [false, false, true] // one in three is bold

export interface Moment {
  heard: Heard | null // null -- the music is silent
  quiet: boolean // somebody else has the word: the scene of midnight
  midnight: number | null // its moment by the clock of `at`
  winter: boolean
  half: number
  at: number // the time of day, ms
}

export interface Line {
  text: string
  seconds: number
}

export interface Memory {
  used: string[] // the lines that were said, the last one at the end
  announced: string // the last `play` that was
}

export interface HostNeeds {
  phrases: Phrases
  memory: Memory
  keep(memory: Memory): void
  random(): number
}

// A long line stays longer, and none as long as APART_S.
export const secondsOf = (text: string): number =>
  Math.min(10, Math.max(4, 3 + 0.06 * Array.from(text).length))

export function sectionAt(midnight: number | null, at: number): Section {
  if (midnight === null) return 'between'
  if (at < midnight) return midnight - at <= NEAR_MS ? 'near' : 'between'
  return at - midnight < AFTER_MS ? 'after' : 'between'
}

export class Host {
  private last: number | null = null // seconds, as `now` has them
  private gap = 0
  private tones: boolean[] = []
  private shown: { until: number; track: string | null; next: string | null } | null = null
  private readonly memory: Memory

  constructor(private readonly needs: HostNeeds) {
    this.memory = { ...needs.memory, used: [...needs.memory.used] }
  }

  // Called many times a second; `now` -- seconds of a clock that never goes back. A line to
  // say, null to be silent, or nothing when all stays as it is.
  look(now: number, moment: Moment): Line | null | undefined {
    const { heard, quiet } = moment
    if (this.last === null) {
      this.last = now - APART_S // a track may be announced at once, and the first joke waits
      this.gap = APART_S + this.chance()
    }
    if (this.shown && this.isOver(now, moment)) {
      this.shown = null
      return null
    }
    if (!heard || quiet || now - this.last < APART_S) return undefined
    const isNews = heard.play !== this.memory.announced && heard.second <= LATE_S
    if (!isNews && now - this.last < this.gap) return undefined
    const chosen = this.choose(isNews ? 'track' : sectionAt(moment.midnight, moment.at), moment)
    this.last = now
    this.gap = this.chance()
    if (isNews) this.memory.announced = heard.play
    if (chosen)
      this.memory.used = [...this.memory.used.filter((l) => l !== chosen.line), chosen.line]
    this.needs.keep(this.memory)
    if (!chosen) return undefined
    const seconds = secondsOf(chosen.text)
    this.shown = {
      until: now + seconds,
      track: chosen.names.track ? heard.play : null,
      next: chosen.names.next ? (heard.next?.play ?? null) : null,
    }
    return { text: chosen.text, seconds }
  }

  private isOver(now: number, { heard, quiet }: Moment): boolean {
    if (!this.shown || !heard || quiet) return true
    const { until, track, next } = this.shown
    return (
      now >= until ||
      (track !== null && track !== heard.play) ||
      (next !== null && next !== heard.next?.play)
    )
  }

  private chance(): number {
    const [least, most] = GAP_S
    return least + this.needs.random() * (most - least)
  }

  private choose(section: Section, { heard, winter, half }: Moment): Chosen | null {
    if (!heard) return null
    if (this.tones.length === 0) this.tones = [...TONES]
    const [bold = false] = this.tones.splice(Math.floor(this.needs.random() * this.tones.length), 1)
    const names = { track: heard.said, next: heard.next?.said ?? null }
    const wish = { section, bold, winter, half }
    return choose(this.needs.phrases, names, this.memory.used, wish, this.needs.random)
  }
}
