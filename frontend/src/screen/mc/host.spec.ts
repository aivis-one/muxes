import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { Heard } from '../evening'
import { Host, secondsOf, sectionAt, type Memory, type Moment } from './host'
import { USUAL } from './lines'
import { recall, keep } from './memory'
import { PHRASES as phrases, readPhrases } from './standin'

const TICK_S = 0.16

// Chance that is the same every time.
function dice(seed = 1): () => number {
  let state = seed
  return () => (state = (state * 48271) % 2147483647) / 2147483647
}

interface Said {
  at: number
  text: string
  over: number
  line: string
}

const track = (play: string, more: Partial<Heard> = {}): Heard => ({
  play,
  said: `имя ${play}`,
  guest: null,
  second: 0,
  next: null,
  ...more,
})

// A show by hand: what is heard at each second of it.
class Show {
  now = 1000
  said: Said[] = []
  memory: Memory = { used: [], done: [], announced: '' }
  shown = false
  moment: Moment = {
    ...{ heard: null, coming: [], quiet: false, midnight: null },
    ...{ winter: true, half: 0, at: 0 },
  }
  host: Host
  constructor(
    private readonly random = dice(),
    text = phrases,
  ) {
    this.host = this.open(text)
  }
  open(text = phrases): Host {
    this.shown = false
    return (this.host = new Host({
      ...{ phrases: text, unnamed: 'Гость', memory: this.memory, random: this.random },
      keep: (memory) => (this.memory = structuredClone(memory)),
      drop: () => {},
    }))
  }
  play(seconds: number, heard: Heard | null, more: Partial<Moment> = {}): this {
    const begun = this.now
    const from = this.moment.at
    for (let t = 0; t < seconds; t += TICK_S) {
      this.now = begun + t
      Object.assign(this.moment, more, { at: from + t * 1000 })
      this.moment.heard = heard && { ...heard, second: heard.second + t }
      const line = this.host.look(this.now, { ...this.moment })
      const last = this.said.at(-1)
      if (line) {
        const used = this.memory.used.at(-1) as string
        this.said.push({ at: this.now, text: line.text, over: Infinity, line: used })
      } else if (line === null && last) last.over = this.now
      if (line !== undefined) this.shown = line !== null
    }
    this.now = begun + seconds
    return this
  }
}

describe('a track a guest asked for', () => {
  const order = (guest: string, more: Partial<Heard> = {}) => track('a', { guest, ...more })

  it('is announced with the name, in the words of an order and no others', () => {
    const show = new Show()
    show.play(20, order('Анна'))
    expect(show.said.map(({ text }) => text)).toEqual([
      expect.stringMatching(/^Анна, «имя a»! order/),
    ])
    show.play(20, track('b'))
    expect(show.said.at(-1)?.text).toMatch(/^«имя b»! track/)
  })

  it('has a word for a name that may not be shown', () => {
    const show = new Show().play(20, order(''))
    expect(show.said[0]?.text).toMatch(/^Гость, «имя a»! order/)
  })

  it('takes the name as text, whatever is in it', () => {
    const show = new Show().play(20, order('{track}$&'))
    expect(show.said[0]?.text).toMatch(/^\{track\}\$&, «имя a»!/)
  })

  it('and the name goes away with the track', () => {
    const show = new Show(dice(), readPhrases('[untitled]\nх\n[order]\n{guest} пляшет.'))
    show.play(3, order('Анна'))
    expect(show.said[0]?.over).toBe(Infinity)
    show.play(1, track('b'))
    expect(show.said[0]?.over).toBeLessThan(1004)
  })
})

describe('the evening of the fly', () => {
  it('test_probe_MX_14_an_evening_of_twenty_tracks', () => {
    for (const winter of [true, false]) {
      const show = new Show(dice(winter ? 3 : 4))
      const names = Array.from({ length: 21 }, (_, i) => `трек-${i}`)
      for (let i = 0; i < 20; i++) {
        const next = { play: names[i + 1] as string, said: `имя ${names[i + 1]}` }
        show.play(100, track(names[i] as string, { next }), { winter })
      }
      const { said } = show
      const news = said.filter(({ line }) => line.includes('{track}'))
      const jokes = said.filter(({ line }) => !line.includes('{track}'))
      expect(news.map(({ text }) => /имя (трек-\d+)»/.exec(text)?.[1])).toEqual(names.slice(0, 20))
      news.forEach(({ at }, i) => expect(at - 1000 - i * 100).toBeLessThan(15.5))
      const gaps = said.slice(1).map(({ at }, i) => at - (said[i] as Said).at)
      expect(Math.min(...gaps)).toBeGreaterThanOrEqual(15)
      expect(Math.max(...gaps)).toBeLessThan(USUAL.gap[1] + 1)
      expect(jokes.length).toBeGreaterThanOrEqual(30)
      expect(jokes.length).toBeLessThanOrEqual(40)
      expect(new Set(said.map(({ line }) => line)).size).toBe(said.length) // nothing twice
      const kinds = new Map(phrases.all.map((each) => [each.line, each]))
      const bold = said.filter(({ line }) => kinds.get(line)?.bold).length
      expect(bold / said.length).toBeGreaterThan(0.3)
      expect(bold / said.length).toBeLessThan(0.37)
      if (!winter) expect(said.filter(({ line }) => kinds.get(line)?.winter)).toEqual([])
      console.log(`winter ${winter}: ${news.length} announced, ${jokes.length} jokes, ${bold} bold`)
    }
  })

  it('test_probe_MX_14_five_minutes_with_no_network', () => {
    // three tracks are here, and nothing new is told
    const show = new Show()
    show.play(100, track('a', { next: { play: 'b', said: 'имя b' } }))
    show.play(100, track('b', { next: { play: 'c', said: 'имя c' } }))
    show.play(100, track('c'))
    expect(show.said.length).toBeGreaterThanOrEqual(7)
    expect(new Set(show.said.map(({ line }) => line)).size).toBe(show.said.length)
  })

  it('test_probe_MX_14_no_name_of_another_track', () => {
    const only = readPhrases(
      '[track]\nЭто {track}.\n[between]\nДальше {next}.\n[between spare]\nЖ-ж.',
    )
    const next = { play: 'b', said: 'имя b' }
    // the track is left under its bubble
    const show = new Show(dice(), only).play(1, track('a', { next }))
    expect(show.said).toMatchObject([{ text: 'Это имя a.' }])
    show.play(1, track('b'))
    expect(show.shown).toBe(false)
    expect(show.said[0]?.over).toBeLessThan(1001 + TICK_S)
    // another is next, under the bubble that names it; the bubble of a track stays then
    const other = new Show(dice(), only).play(2, track('a', { next }))
    other.play(1, track('a', { next: { play: 'c', said: 'имя c' }, second: 2 }))
    expect(other.shown).toBe(true)
    other.play(60, track('a', { next, second: 40 }))
    while (!other.shown) other.play(TICK_S, track('a', { next, second: 99 }))
    expect(other.said.at(-1)?.text).toBe('Дальше имя b.')
    other.play(TICK_S, track('a', { next: { play: 'c', said: 'имя c' }, second: 99 }))
    expect(other.shown).toBe(false)
    // changed just before the words, and gone
    const late = new Show(dice(), only).play(34, track('a', { next }))
    late.play(20, track('a', { next: { play: 'c', said: 'имя c' }, second: 34 }))
    late.play(50, track('a', { second: 54 }))
    expect(late.said.slice(1).map(({ text }) => text)).toEqual(['Дальше имя c.', 'Ж-ж.'])
  })

  it('test_probe_MX_14_silent_at_midnight', () => {
    const at = Date.UTC(2026, 11, 31, 21)
    const show = new Show()
    show.moment.at = at - 21 * 60_000
    const midnight = at
    show.play(80, track('a'), { midnight })
    show.play(80, track('a', { second: 80 }))
    const sectionOf = ({ line }: Said) => phrases.all.find((each) => each.line === line)?.section
    expect(show.said.map(sectionOf)).toEqual(['track', 'between', 'near', 'near'])
    // the scene comes in the middle of a bubble
    while (!show.shown) show.play(TICK_S, track('a', { second: 99 }))
    const before = show.said.length
    show.play(120, track('b'), { quiet: true })
    expect(show.shown).toBe(false)
    expect(show.said.at(-1)?.over).toBeLessThan(show.now - 119)
    expect(show.said).toHaveLength(before)
    show.moment.at = at + 60_000
    show.play(90, track('b', { second: 99 }), { quiet: false })
    expect(show.said.slice(before).map(sectionOf)).toEqual(['after', 'after', 'after'])
  })

  it('test_probe_MX_14_one_speaks_after_a_reload', () => {
    const show = new Show()
    show.play(200, track('a'))
    show.play(20, track('b'))
    const before = show.said.map(({ line }) => line)
    show.open()
    show.play(200, track('b', { second: 20 })) // taken up from its middle
    const after = show.said.slice(before.length)
    expect(after[0]?.line).not.toContain('{track}')
    expect((after[0] as Said).at - 1220).toBeGreaterThanOrEqual(USUAL.gap[0])
    expect(after.filter(({ line }) => before.includes(line))).toEqual([])
    // on a laptop that knows nothing the track is no news either
    const other = new Show()
    other.play(20, track('b', { second: 31 }))
    expect(other.said).toEqual([])
  })
})

describe('the time to speak', () => {
  it('waits for a track that came too soon, and passes by one that is no news', () => {
    const show = new Show()
    show.play(5, track('a')).play(5, track('b')).play(20, track('c'))
    expect(
      show.said.map(({ at, text }) => [Math.round(at - 1000), /имя (.)/.exec(text)?.[1]]),
    ).toEqual([
      [0, 'a'],
      [15, 'c'],
    ])
    const slow = new Show()
    slow.play(1, track('a')).play(60, track('b', { second: 30 }))
    expect(slow.said.filter(({ line }) => line.includes('{track}'))).toHaveLength(1)
  })

  it('announces the same track again when it is another playing', () => {
    const show = new Show().play(40, track('a')).play(5, track('again', { said: 'имя a' }))
    const news = show.said.filter(({ line }) => line.includes('{track}'))
    expect(news).toHaveLength(2)
    expect(news[0]?.line).not.toBe(news[1]?.line)
  })

  it('is silent with no music, and takes its bubble away with it', () => {
    const show = new Show().play(1, track('a'))
    expect(show.shown).toBe(true)
    show.play(100, null)
    expect([show.shown, show.said.length]).toEqual([false, 1])
  })

  it('stays silent with a file of nothing, and does not ask it at every moment', () => {
    const show = new Show(dice(), readPhrases(''))
    const kept = vi.spyOn(show, 'memory', 'set')
    show.play(100, track('a'))
    expect(show.said).toEqual([])
    expect(kept.mock.calls.length).toBeLessThan(5)
  })

  it('knows the hours round midnight', () => {
    const at = 1e12
    const minutes = (count: number) => sectionAt(at, at + count * 60_000)
    expect([-21, -20, -1, 0, 359, 360].map(minutes)).toEqual([
      'between',
      'near',
      'near',
      'after',
      'after',
      'between',
    ])
    expect(sectionAt(null, at)).toBe('between')
  })

  it('shows a bubble as long as it is read, and less than the time between two', () => {
    expect([secondsOf('Ж'), secondsOf('а'.repeat(50)), secondsOf('а'.repeat(120))]).toEqual([
      4, 6, 10,
    ])
  })
})

describe('the memory of the tab', () => {
  beforeEach(() => {
    vi.unstubAllGlobals()
    sessionStorage.clear()
  })

  it('has what was kept, and nothing of what is spoilt', () => {
    expect(recall()).toEqual({ used: [], done: [], announced: '' })
    keep({ used: ['раз', 'два'], done: ['x'], announced: 'p' })
    expect(recall()).toEqual({ used: ['раз', 'два'], done: ['x'], announced: 'p' })
    for (const bad of ['{', 'null', '7', '{"used": 5, "announced": {}}', '{"used": [1, null]}']) {
      sessionStorage.setItem('muxes.said', bad)
      expect(recall()).toEqual({ used: [], done: [], announced: '' })
    }
  })

  it('may be closed to the page, and the fly speaks on and repeats nothing', () => {
    const closed = () => {
      throw new DOMException('denied', 'SecurityError')
    }
    vi.stubGlobal('sessionStorage', { getItem: closed, setItem: closed })
    const said: string[] = []
    const own = { unnamed: 'Гость', memory: recall(), keep, drop: () => {} }
    const host = new Host({ phrases, ...own, random: dice() })
    const moment = { coming: [], quiet: false, midnight: null, winter: true, half: 0, at: 0 }
    for (let t = 0; t < 600; t++) {
      const line = host.look(t, { ...moment, heard: track('a', { second: t }) })
      if (line) said.push(line.text)
    }
    expect(said.length).toBeGreaterThan(12)
    expect(new Set(said).size).toBe(said.length)
    vi.stubGlobal('sessionStorage', undefined)
    expect(recall()).toEqual({ used: [], done: [], announced: '' })
    expect(() => keep({ used: [], done: [], announced: '' })).not.toThrow()
  })
})
