// When the fly speaks, and which words it takes. No picture and no sound here: the time, the
// chance and the memory come from outside.
//
// The words are chosen by the screen, for it alone knows what it has said, and it has all of
// them with no network. It speaks of what is heard and of what is next at that very moment; a
// bubble with a name that is not so any more goes away at once.
//
// Some lines a language model has written, and the server has sent them beforehand
// (./lines.ts). When one is here for the moment, it is said, and else a phrase is: she waits
// for nothing. One that is of no use any more -- its track is gone, midnight has come, the owner
// has chosen another edge -- is dropped, and the server is told.
//
// How many of her lines are bold is counted over both. The tones are drawn from a bag, and a
// line of the server takes its own out of it: what the model has not said, the phrases make
// good.

import type { Heard } from '../evening'
import { USUAL, type Lines, type Manner, type Written } from './lines'
import { choose, type Chosen, type Phrases, type Section } from './phrases'

export const APART_S = 15 // from one line to the next, and longer than any bubble stays
export const LATE_S = 30 // a track announced later than that is no news
const NEAR_MS = 20 * 60_000
const AFTER_MS = 6 * 3_600_000
const DONE_MOST = 100

export interface Moment {
  heard: Heard | null // null -- the music is silent
  coming: string[] // the plays that are still to sound
  quiet: boolean // somebody else has the word: the scene of midnight
  midnight: number | null // its moment by the clock of `at`
  winter: boolean
  half: number
  at: number // the time of day, ms
}

export interface Line {
  text: string
  seconds: number
  id: string | null // of a line of the server
}

export interface Memory {
  used: string[] // the phrases that were said, the last one at the end
  done: string[] // the lines of the server that were said or dropped, by their `id`
  announced: string // the last `play` that was
}

export interface HostNeeds {
  phrases: Phrases
  unnamed: string // in place of the name of a guest that may not be shown
  memory: Memory
  keep(memory: Memory): void
  drop(id: string): void // a line of the server will not be said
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
  private manner: Manner = USUAL
  private written: Written[] = []

  constructor(private readonly needs: HostNeeds) {
    const { used, done, announced } = needs.memory
    this.memory = { used: [...used], done: [...done], announced }
  }

  receive({ lines, ...manner }: Lines): void {
    const { edge, gap } = this.manner
    if (manner.edge !== edge) this.tones = []
    this.manner = manner
    if (manner.gap.join() !== gap.join()) this.gap = this.chance()
    this.written = lines.filter(({ id }) => !this.memory.done.includes(id))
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
    this.sift(moment)
    if (!heard || quiet || now - this.last < APART_S) return undefined
    const isNews = heard.play !== this.memory.announced && heard.second <= LATE_S
    if (!isNews && now - this.last < this.gap) return undefined
    const news = heard.guest === null ? 'track' : 'order'
    const section = isNews ? news : sectionAt(moment.midnight, moment.at)
    // a track somebody asked for is announced by a phrase: the model has not heard the name
    const line = this.written.find((each) => each.section === section && each.play === heard.play)
    const chosen = line ? null : this.choose(section, moment)
    this.last = now
    this.gap = this.chance()
    if (isNews) this.memory.announced = heard.play
    if (line) return this.take(line, now)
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
    return { text: chosen.text, seconds, id: null }
  }

  private take(line: Written, now: number): Line {
    this.finish(line)
    if (!this.bag().includes(line.bold)) this.fill()
    const at = this.tones.indexOf(line.bold)
    if (at >= 0) this.tones.splice(at, 1)
    const seconds = secondsOf(line.text)
    this.shown = { until: now + seconds, track: line.play, next: null }
    return { text: line.text, seconds, id: line.id }
  }

  // No word is said of it twice, by this page or by the next one.
  private finish(line: Written): void {
    this.written = this.written.filter((each) => each !== line)
    this.memory.done = [...this.memory.done, line.id].slice(-DONE_MOST)
    this.needs.keep(this.memory)
  }

  // What will not be said is given back. In silence nothing is judged: it may be a moment
  // between two tracks, or midnight.
  private sift({ heard, quiet, coming, midnight, at }: Moment): void {
    if (!heard || quiet) return
    const now = sectionAt(midnight, at)
    const isOf = ({ play, section, edge }: Written): boolean => {
      if (edge !== this.manner.edge) return false
      if (section !== 'track') return play === heard.play && section === now
      if (play !== heard.play) return coming.includes(play)
      return play !== this.memory.announced && heard.second <= LATE_S
    }
    for (const line of this.written) {
      if (isOf(line)) continue
      this.finish(line)
      this.needs.drop(line.id)
    }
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
    const [least, most] = this.manner.gap
    return least + this.needs.random() * (most - least)
  }

  // The tones that are left of the share the owner has chosen.
  private bag(): boolean[] {
    if (this.tones.length === 0) this.fill()
    return this.tones
  }

  private fill(): void {
    const { bold, of } = this.manner
    this.tones.push(...Array.from({ length: of }, (_, i) => i < bold))
  }

  private choose(section: Section, { heard, winter, half }: Moment): Chosen | null {
    if (!heard) return null
    const { bold: share, sober } = this.manner
    const tones = this.bag()
    const [bold = false] = tones.splice(Math.floor(this.needs.random() * tones.length), 1)
    const { phrases, unnamed, random } = this.needs
    const guest = heard.guest === '' ? unnamed : heard.guest
    const names = { track: heard.said, guest, next: heard.next?.said ?? null }
    const wish = { section, bold, mild: share === 0, sober, winter, half }
    return choose(phrases, names, this.memory.used, wish, random)
  }
}
