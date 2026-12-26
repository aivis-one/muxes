import { describe, expect, it } from 'vitest'
import type { Heard } from '../evening'
import { Host, type Line, type Memory, type Moment } from './host'
import { readLines, type Lines, type Written } from './lines'
import { choose, type Section } from './phrases'
import { PHRASES as phrases, readPhrases } from './standin'

const TICK_S = 0.25
const TRACK_S = 100
const FADE_S = 10

function dice(seed = 1): () => number {
  let state = seed
  return () => (state = (state * 48271) % 2147483647) / 2147483647
}

const EDGES: Record<string, { bold: number; of: number; sober: boolean }> = {
  mild: { bold: 0, of: 1, sober: true },
  usual: { bold: 1, of: 3, sober: false },
  harsh: { bold: 3, of: 4, sober: false },
}
const manner = (edge: string, gap: [number, number] = [35, 45]): Omit<Lines, 'lines'> => ({
  ...{ edge, gap },
  ...(EDGES[edge] as (typeof EDGES)[string]),
})

const track = (play: string, second = 0, next: string | null = null): Heard => ({
  ...{ play, second, said: `имя ${play}`, guest: null },
  next: next === null ? null : { play: next, said: `имя ${next}` },
})
const moment = (heard: Heard | null, more: Partial<Moment> = {}): Moment => ({
  ...{ heard, coming: ['b', 'c'], quiet: false, midnight: null, winter: true, half: 0, at: 0 },
  ...more,
})
const written = (id: string, more: Partial<Written> = {}): Written => ({
  ...{ id, play: 'a', section: 'track', edge: 'usual', bold: false, text: `Реплика ${id}.` },
  ...more,
})

interface Hand {
  host: Host
  dropped: string[]
  memory: Memory
}
const nothing = (): Memory => ({ used: [], done: [], announced: '' })
function open(memory = nothing(), seed = 1, text = phrases): Hand {
  const hand: Hand = { dropped: [], memory } as unknown as Hand
  hand.host = new Host({
    unnamed: 'Гость',
    ...{ phrases: text, memory, random: dice(seed) },
    keep: (now) => (hand.memory = structuredClone(now)),
    drop: (id) => hand.dropped.push(id),
  })
  return hand
}

// The server by the rules of backend/app/mc/plan.py: one question at a time, the next track
// at its fifteenth second, a joke only when there is time for it. It answers in `slow`
// seconds, and one answer in `bad` is good for nothing.
class Server {
  asked = 0
  shown = 0
  given: Written[] = []
  private waits: { line: Written; at: number } | null = null
  constructor(
    private readonly edge: string,
    private readonly slow: number,
    private readonly bad: number,
    private readonly most = Infinity,
  ) {}
  step(now: number, play: number, second: number, last: number): boolean {
    if (this.waits && now >= this.waits.at) {
      const good = this.asked % this.bad !== 0
      if (good) this.given = [...this.given, this.waits.line]
      this.waits = null
      return good
    }
    if (this.waits || this.given.length >= 3 || this.shown + this.given.length >= this.most) {
      return false
    }
    const has = (of: string, section: string): boolean =>
      this.given.some((each) => each.play === of && each.section === section)
    const due = Math.max(now, Math.max(last, now - second) + 45)
    if (second >= 15 && !has(`t${play + 1}`, 'track')) this.ask(now, `t${play + 1}`, 'track')
    else if (second >= 5 && due <= now + TRACK_S - second - FADE_S && !has(`t${play}`, 'between')) {
      this.ask(now, `t${play}`, 'between')
    }
    return false
  }
  private ask(now: number, play: string, section: 'track' | 'between'): void {
    const { bold, of } = EDGES[this.edge] as (typeof EDGES)[string]
    const line = written(`n${this.asked}`, {
      ...{ play, section, edge: this.edge, bold: this.asked % of < bold },
    })
    this.asked += 1
    this.waits = { line, at: now + this.slow }
  }
  said(id: string, was: boolean): void {
    this.given = this.given.filter((each) => each.id !== id)
    if (was) this.shown += 1
  }
}

describe('test_probe_MX_17_an_evening_of_four_hours', () => {
  it.each([
    ['mild', 3],
    ['usual', 3],
    ['harsh', 3],
    ['usual', 60],
  ])('on the edge %s, a model that answers in %d s', (edge, slow) => {
    const server = new Server(edge, slow, 10)
    const hand = open()
    hand.host.receive({ ...manner(edge), lines: [] })
    const said: { line: Line; bold: boolean; drink: boolean }[] = []
    const kinds = new Map(phrases.all.map((each) => [each.line, each]))
    let last = -Infinity
    for (let now = 0; now < 4 * 3600; now += TICK_S) {
      const play = Math.floor(now / TRACK_S)
      const second = now % TRACK_S
      const tell = Number.isInteger(now) && server.step(now, play, second, last)
      if (tell) hand.host.receive({ ...manner(edge), lines: server.given })
      const before = new Map(server.given.map((each) => [each.id, each]))
      const heard = track(`t${play}`, second, `t${play + 1}`)
      const line = hand.host.look(now, moment(heard, { coming: [`t${play + 1}`], winter: false }))
      for (const id of hand.dropped.splice(0)) server.said(id, false)
      if (!line) continue
      const own = line.id === null ? null : (before.get(line.id) as Written)
      if (own) {
        server.said(own.id, true)
        last = now
        expect(own.play).toBe(`t${play}`)
      }
      const phrase = kinds.get(hand.memory.used.at(-1) as string)
      said.push({ line, bold: (own ?? phrase)?.bold === true, drink: !own && !!phrase?.drink })
    }
    const bold = said.filter((each) => each.bold).length / said.length
    const { bold: share, of } = EDGES[edge] as (typeof EDGES)[string]
    expect(Math.abs(bold - share / of)).toBeLessThan(share === 0 ? 1e-9 : 0.03)
    if (edge === 'mild') expect(said.some((each) => each.drink)).toBe(false)
    expect(said.length).toBeGreaterThan(4 * 95)
    const texts = said.flatMap(({ line }) => (line.id === null ? [] : [line.text]))
    expect(new Set(texts).size).toBe(texts.length)
    expect(texts.length).toBe(server.shown)
    if (slow === 3) expect(server.shown).toBeGreaterThan(0.8 * said.length)
    console.log(
      `${edge}, ${slow} s: said ${said.length}, bold ${bold.toFixed(3)}, asked ${server.asked}, ` +
        `shown ${server.shown}, phrases ${said.length - server.shown}`,
    )
  })
})

describe('the lines of the server', () => {
  it('announce no track a guest has asked for, whatever came of a line for it', () => {
    const { host } = open()
    host.receive({ ...manner('usual'), lines: [written('news')] })
    const said = host.look(0, moment({ ...track('a'), guest: 'Анна' }))
    expect(said?.text).toMatch(/^Анна, «имя a»! order/)
  })

  it('are said at their own moment, each once, before the phrases', () => {
    const { host } = open()
    const joke = written('joke', { section: 'between' })
    host.receive({ ...manner('usual'), lines: [joke, written('news')] })
    const said: (string | null)[] = []
    for (let t = 0; t < 100; t++) {
      const line = host.look(t, moment(track('a', t)))
      if (line) said.push(line.id)
      if (t === 60) host.receive({ ...manner('usual'), lines: [joke, written('news')] }) // late
    }
    expect(said.slice(0, 2)).toEqual(['news', 'joke'])
    expect(said.slice(2).every((id) => id === null)).toBe(true)
  })

  it('are given back when they are of no use', () => {
    const { host, dropped } = open()
    const at = 1_000_000_000
    const lines = [
      written('over', { play: 'gone' }),
      written('far', { play: 'c' }),
      written('edge', { edge: 'harsh', section: 'between' }),
      written('soon', { section: 'near' }),
      written('mine', { section: 'between' }),
      written('last', { play: 'gone', section: 'between' }),
    ]
    host.receive({ ...manner('usual'), lines })
    // in silence, and in the scene of midnight, nothing is judged
    host.look(0, moment(null))
    host.look(1, moment(track('a', 40), { quiet: true, at }))
    expect(dropped).toEqual([])
    host.look(2, moment(track('a', 40), { at }))
    expect(dropped).toEqual(['over', 'edge', 'soon', 'last'])
    // midnight has come and gone over the same track
    host.look(3, moment(track('a', 41), { at, midnight: at - 1000 }))
    expect(dropped.slice(4)).toEqual(['mine'])
    // and a word of each is said once, though they come again
    host.receive({ ...manner('usual'), lines })
    host.look(4, moment(track('a', 42), { at, midnight: at - 1000 }))
    expect(dropped).toHaveLength(5)
  })

  it('announce no track that was announced, or that sounds for long', () => {
    const early = open()
    expect(early.host.look(0, moment(track('a')))?.id).toBe(null) // by a phrase: nothing is here
    early.host.receive({ ...manner('usual'), lines: [written('late')] })
    early.host.look(1, moment(track('a', 1)))
    expect(early.dropped).toEqual(['late'])
    const long = open()
    long.host.receive({ ...manner('usual'), lines: [written('late')] })
    long.host.look(0, moment(track('a', 31)))
    expect(long.dropped).toEqual(['late'])
  })

  it('are not said again by a page that is loaded again', () => {
    const first = open()
    first.host.receive({ ...manner('usual'), lines: [written('one')] })
    expect(first.host.look(0, moment(track('a')))?.id).toBe('one')
    const second = open(first.memory)
    second.host.receive({ ...manner('usual'), lines: [written('one')] })
    for (let t = 0; t < 60; t++) {
      expect(second.host.look(t, moment(track('a', 1)))?.id ?? null).toBe(null)
    }
    expect(second.dropped).toEqual([])
  })
})

describe('test_probe_MX_17_changed_in_the_middle', () => {
  it('on the gentle edge nothing bold is said, nor of drink, though it was ready', () => {
    const { host, dropped } = open()
    const bold = { edge: 'harsh', bold: true, section: 'between' } as const
    host.receive({ ...manner('harsh'), lines: [written('one', bold)] })
    host.look(0, moment(track('a', 40)))
    host.receive({ ...manner('mild'), lines: [written('one', bold)] })
    const said: Line[] = []
    for (let t = 1; t < 3000; t++) {
      const line = host.look(t, moment(track(`p${Math.floor(t / 100)}`, t % 100)))
      if (line) said.push(line)
    }
    expect(dropped).toEqual(['one'])
    expect(said.length).toBeGreaterThan(70)
    expect(said.every(({ id, text }) => id === null && !/bold/.test(text))).toBe(true)
  })

  it('another pace is good from the next line on', () => {
    const { host } = open()
    host.receive({ ...manner('usual', [70, 90]), lines: [] })
    const at: number[] = []
    const run = (from: number, to: number): void => {
      for (let t = from; t < to; t++) if (host.look(t, moment(track('a', 40)))) at.push(t)
    }
    run(0, 400)
    const seldom = at.length
    host.receive({ ...manner('usual', [20, 28]), lines: [] })
    run(400, 800)
    expect(seldom).toBeLessThanOrEqual(6)
    expect(at.length - seldom).toBeGreaterThanOrEqual(14)
    expect((at[seldom] as number) - 400).toBeLessThanOrEqual(28)
  })
})

describe('test_probe_MX_17_the_light_one_is_sober', () => {
  it('takes no phrase that is marked, in any section, and falls silent sooner', () => {
    const text = [
      '[untitled]\nx',
      ...['track', 'between', 'near', 'after'].flatMap((name) => [
        `[${name}]\nчисто ${name}`,
        `[${name} drink]\nбокал ${name}`,
        `[${name} bold]\nдерзко ${name}`,
        `[${name} bold drink]\nдерзкий бокал ${name}`,
        `[${name} spare drink]\nзапасной бокал ${name}`,
      ]),
    ].join('\n')
    const { host } = open(nothing(), 3, readPhrases(text))
    host.receive({ ...manner('mild', [15, 16]), lines: [] })
    const said = new Set<string>()
    for (let t = 0; t < 20_000; t++) {
      const midnight = 10_000_000
      const heard = track(`p${Math.floor(t / 100)}`, t % 100)
      const line = host.look(t, moment(heard, { at: t * 1000, midnight }))
      if (line) said.add(line.text)
    }
    expect([...said].sort()).toEqual(['чисто after', 'чисто between', 'чисто near', 'чисто track'])
  })
})

describe('the phrases of a track a guest has sent', () => {
  // The screen asks for them when it knows of the guest (MX-16): the rule is here before it.
  it('are of the same edges: on the gentle one none is bold, nor of drink', () => {
    const text = [
      '[untitled]\nx',
      '[order]\nчисто {guest}',
      '[order drink]\nбокал {guest}',
      '[order bold]\nдерзко {guest}',
      '[order bold drink]\nдерзкий бокал {guest}',
    ].join('\n')
    const all = readPhrases(text)
    const wish = { section: 'order' as Section, winter: true, half: 0, bold: true }
    const names = { track: 'x', guest: 'Анна', next: null }
    const said = (gentle: boolean): Set<string | undefined> => {
      const found = Array.from({ length: 200 }, (_, i) =>
        choose(all, names, [], { ...wish, mild: gentle, sober: gentle }, dice(i + 1)),
      )
      return new Set(found.map((each) => each?.line))
    }
    expect(all.all).toHaveLength(4)
    expect([...said(true)]).toEqual(['чисто {guest}'])
    expect([...said(false)].every((line) => line?.startsWith('дерзк'))).toBe(true)
  })
})

describe('the form of the event', () => {
  it('takes what is of the form and passes by a line that is not', () => {
    const good = { ...manner('usual'), lines: [written('a')] }
    expect(readLines(good)).toEqual(good)
    expect(
      readLines({ ...good, lines: [null, { ...written('b'), text: '' }, written('a')] }),
    ).toEqual(good)
    for (const bad of [{ of: 0 }, { bold: -1 }, { gap: [1] }, { sober: 1 }, { lines: 5 }]) {
      expect(readLines({ ...good, ...bad })).toBeNull()
    }
  })
})
