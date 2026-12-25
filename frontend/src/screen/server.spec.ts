import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { ScreenEvent } from './form'
import { LATE_MS, ServerSource, SILENT_MS, WAITS_MS, type Over } from './server'

// A server of the specs: a queue that takes a word once, as the real one does, a stage, and
// a line the spec breaks.
type Told = Record<string, unknown>
type Way = 'before' | 'after' | number // lost before it came, lost after, or a status

const API = 'https://api.example.com'
const PARTY = '11111111-1111-4111-8111-111111111111'

class Server {
  stage = 0
  attempt = ''
  queue: string[] = [] // what changed it, in order
  posts: string[] = []
  streams: {
    stage: string | null
    page: string | null
    send(text: string): void
    bytes(some: Uint8Array): void
    cut(): void
  }[] = []
  breaks: Way[] = [] // of the next words, one each
  opens: (number | 'fails')[] = [] // of the next streams
  atOnce = 0
  most = 0

  async answer(url: string, init: RequestInit): Promise<Response> {
    const { pathname, searchParams } = new URL(url)
    expect(init.credentials).toBe('include')
    if (pathname.endsWith('/stream')) return this.open(searchParams, init.signal as AbortSignal)
    const body = JSON.parse(String(init.body)) as Told
    this.atOnce += 1
    this.most = Math.max(this.most, this.atOnce)
    await new Promise((done) => setTimeout(done, 5))
    this.atOnce -= 1
    const way = this.breaks.shift()
    this.posts.push(String(body.type ?? 'stage'))
    if (way === 'before') throw new TypeError('Failed to fetch')
    if (typeof way === 'number') return new Response('{}', { status: way })
    const answer = pathname.endsWith('/stage') ? this.take(body) : this.hear(body)
    if (way === 'after') throw new TypeError('Failed to fetch')
    return answer
  }

  private take(body: Told): Response {
    if (body.attempt !== this.attempt) {
      if (body.seen !== this.stage) return new Response('{}', { status: 409 })
      this.stage += 1
      this.attempt = String(body.attempt)
    }
    return new Response(JSON.stringify({ stage: this.stage }))
  }

  private hear(body: Told): Response {
    if (body.stage !== this.stage) return new Response('{}', { status: 409 })
    const word = [body.type, body.play ?? body.line, body.second ?? body.why]
      .filter((x) => x)
      .join(' ')
    if (!this.queue.includes(word)) this.queue.push(word)
    return new Response(null, { status: 204 })
  }

  private open(params: URLSearchParams, signal: AbortSignal): Response {
    const way = this.opens.shift()
    if (way === 'fails') throw new TypeError('Failed to fetch')
    if (way !== undefined) return new Response('{}', { status: way })
    let sink: ReadableStreamDefaultController<Uint8Array>
    const body = new ReadableStream<Uint8Array>({ start: (given) => void (sink = given) })
    const encoder = new TextEncoder()
    signal.addEventListener('abort', () => {
      try {
        sink.error(new DOMException('', 'AbortError'))
      } catch {
        return // it was cut before
      }
    })
    this.streams.push({
      stage: params.get('stage'),
      page: params.get('page'),
      send: (text) => sink.enqueue(encoder.encode(text)),
      bytes: (some) => sink.enqueue(some),
      cut: () => sink.close(),
    })
    return new Response(body)
  }

  get last() {
    const last = this.streams.at(-1)
    if (!last) throw new Error('nobody listens')
    return last
  }

  tell(event: string, data: unknown): void {
    this.last.send(`event: ${event}\ndata: ${JSON.stringify(data)}\n\n`)
  }

  snapshot(more: Told = {}): void {
    this.tell('snapshot', { state: 'live', next: [], playing: null, stage: this.stage, ...more })
  }
}

let server: Server
let source: ServerSource
let shown: Told[]
let skips: string[]
let rehearsals: string[]
let overs: Over[]
let crowds: boolean[]
let lines: Told[]

const pass = (ms: number): Promise<unknown> => vi.advanceTimersByTimeAsync(ms)
const started = (play: string): ScreenEvent => ({ type: 'started', play })
const position = (play: string, second: number): ScreenEvent => ({ type: 'position', play, second })
const failed = (play: string, why: 'file' | 'link' | 'network'): ScreenEvent => ({
  type: 'failed',
  play,
  why,
})

beforeEach(async () => {
  vi.useFakeTimers()
  vi.spyOn(console, 'warn').mockImplementation(() => {})
  server = new Server()
  vi.stubGlobal('fetch', (url: string, init: RequestInit) => server.answer(url, init))
  shown = []
  skips = []
  rehearsals = []
  overs = []
  crowds = []
  lines = []
  sessionStorage.clear()
  source = new ServerSource(API, PARTY, {
    over: (why) => overs.push(why),
    crowded: (yes) => crowds.push(yes),
  })
  source.listen({
    snapshot: (raw) => shown.push(raw as Told),
    skip: (play) => skips.push(play),
    rehearse: (id) => rehearsals.push(id),
    lines: (raw) => lines.push(raw as Told),
  })
  await pass(0)
})

afterEach(() => {
  source.close()
  vi.useRealTimers()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

async function begun(): Promise<void> {
  server.snapshot()
  await pass(0)
  source.begin()
  await pass(20)
  server.snapshot()
  await pass(0)
}

describe('what the screen tells', () => {
  // Every word lost in every way, one place at a time, and all of them at once.
  const evening = (): void => {
    source.begin()
    source.send(started('a'))
    source.send(failed('b', 'file'))
    source.send(started('c'))
    source.send(position('c', 5))
    source.send({ type: 'finished', play: 'c' })
  }
  const whole = ['started a', 'failed b file', 'started c', 'position c 5', 'finished c']
  const steps = whole.length + 1 // the stage is the first
  const lost = (['before', 'after', 503, 429, 500] as Way[]).flatMap((way) =>
    Array.from({ length: steps }, (_, at) => ({ way, at })),
  )

  it.each(lost)(
    'test_probe_MX_10_the_line_breaks_at_every_step: $way, word $at',
    async ({ way, at }) => {
      const none = undefined as unknown as Way
      server.breaks = Array.from({ length: steps + 1 }, (_, each) => (each === at ? way : none))
      server.snapshot()
      await pass(0)
      evening()
      await pass(60_000)
      expect(server.queue).toEqual(whole)
      expect(server.stage).toBe(1)
      expect(server.most).toBe(1) // never two on their way
      expect(server.posts).toHaveLength(steps + 1)
    },
  )

  it('goes on after ten minutes with no line, in the order it was', async () => {
    await begun()
    server.breaks = Array.from({ length: 1000 }, () => 'before' as const)
    evening()
    for (let second = 5; second < 100; second += 5) source.send(position('d', second))
    await pass(600_000)
    expect(server.queue).toEqual([])
    expect(server.posts.length).toBeLessThan(60)
    server.breaks = []
    dispatchEvent(new Event('online')) // and does not wait for its turn
    await pass(100)
    expect(server.queue).toEqual([
      ...['started a', 'failed b file', 'started c', 'finished c'],
      'position d 95', // of the places the last alone
    ])
  })

  it('keeps what it had to tell before the press, and tells no place of a link', async () => {
    server.snapshot()
    source.send(failed('a', 'file'))
    source.send({ type: 'finished', play: 'b' })
    source.send(failed('c', 'network'))
    await pass(60_000)
    expect(server.posts).toEqual([])
    source.begin()
    source.begin()
    source.send(started('d'))
    await pass(100)
    expect(server.posts).toEqual(['stage', 'failed', 'finished', 'started'])
    expect(server.queue).toEqual(['failed a file', 'finished b', 'started d'])
  })

  it('takes the stage it saw, once it saw one', async () => {
    source.begin()
    source.send(started('a'))
    await pass(1000)
    expect(server.posts).toEqual([])
    server.stage = 7
    server.snapshot()
    await pass(100)
    expect([server.stage, server.queue]).toEqual([8, ['started a']])
    // and from now on it listens as the one that has it
    expect(server.streams.map(({ stage }) => stage)).toEqual([null, '8'])
    expect(new Set(server.streams.map(({ page }) => page)).size).toBe(1)
  })

  it('passes by a word the server does not take', async () => {
    await begun()
    server.breaks = [422, 403]
    for (const play of ['a', 'b', 'c']) source.send(started(play))
    await pass(100)
    expect(server.queue).toEqual(['started c'])
    expect(vi.mocked(console.warn).mock.calls.flat()).toEqual([
      'the server does not take "started": 422',
      'the server does not take "started": 403',
    ])
  })

  it.each([
    [409, 'elsewhere'],
    [404, 'gone'],
  ] as const)('stops at %i: %s', async (status, why) => {
    await begun()
    server.breaks = [status]
    source.send(started('a'))
    source.send(started('b'))
    await pass(60_000)
    source.send(started('c'))
    source.begin()
    await pass(60_000)
    expect(overs).toEqual([why])
    expect(server.queue).toEqual([])
    expect(server.posts).toEqual(['stage', 'started'])
    expect(server.streams).toHaveLength(2)
  })

  it('does not take the stage from who was quicker', async () => {
    server.snapshot()
    await pass(0)
    server.stage = 1
    source.begin()
    source.send(started('a'))
    await pass(1000)
    expect([overs, server.stage, server.queue]).toEqual([['elsewhere'], 1, []])
  })
})

describe('what the screen is told', () => {
  it('counts the snapshots itself, over any number of streams', async () => {
    server.snapshot({ version: 99 })
    server.snapshot()
    await pass(0)
    server.last.cut()
    await pass(WAITS_MS[0])
    server.snapshot()
    await pass(0)
    expect(shown.map(({ version }) => version)).toEqual([1, 2, 3])
  })

  it('reads an event that comes in pieces, and passes by what it does not know', async () => {
    const text = ': alive\n\nevent: snapshot\ndata: {"stage": 0, "title": "Ёлка", "now": 5}\n\n'
    for (const byte of new TextEncoder().encode(text)) server.last.bytes(Uint8Array.of(byte))
    server.tell('encore', { id: 'a' })
    server.tell('rehearse', { id: 1, at: 5 })
    server.tell('rehearse', { id: 'a' })
    server.tell('rehearse', { id: 'b', at: 5 })
    server.last.send('event: snapshot\ndata: {"stage"\n\n')
    server.tell('skip', { play: 'a' })
    await pass(100)
    expect(shown).toEqual([{ stage: 0, title: 'Ёлка', now: 5, version: 1 }])
    expect(skips).toEqual(['a'])
    expect(rehearsals).toEqual(['b'])
  })

  // The laptop's own clock is an hour and more away from the server's.
  const HOUR = 3_600_000
  it.each([-HOUR, 0, 9 * HOUR])(
    'test_probe_MX_12_an_old_rehearsal_is_not_played: the laptop is %i ms ahead',
    async (ahead) => {
      const real = (): number => Date.now() - ahead
      server.snapshot({ now: real() })
      await pass(0)
      const pressed = real()
      await pass(LATE_MS)
      server.tell('rehearse', { id: 'in time', at: pressed })
      await pass(0)
      expect(rehearsals).toEqual(['in time'])
      await pass(1)
      server.tell('rehearse', { id: 'late', at: pressed })
      await pass(0)
      expect(rehearsals).toEqual(['in time'])
      server.tell('rehearse', { id: 'new', at: real() + 300 }) // the way of a snapshot
      await pass(0)
      expect(rehearsals).toEqual(['in time', 'new'])
    },
  )

  it('judges a rehearsal by a new stream, once the laptop has slept', async () => {
    const SLEPT = 30_000
    const awake = performance.now.bind(performance)
    server.snapshot({ now: Date.now() })
    await pass(0)
    const pressed = Date.now()
    await pass(SLEPT)
    vi.spyOn(performance, 'now').mockImplementation(() => awake() - SLEPT)
    // all that lay in the line comes at once
    const lay = [
      `event: rehearse\ndata: {"id": "old", "at": ${pressed}}\n\n`,
      `event: snapshot\ndata: {"stage": 0, "now": ${pressed}}\n\n`,
    ]
    server.last.send(lay.join(''))
    await pass(0)
    expect([rehearsals, server.streams.length]).toEqual([[], 2])
    server.snapshot({ now: Date.now() })
    await pass(0)
    expect(rehearsals).toEqual([])
    // and one that is not old is played, after the same question
    vi.mocked(performance.now).mockImplementation(() => awake() - 2 * SLEPT)
    server.tell('rehearse', { id: 'new', at: Date.now() })
    await pass(0)
    expect([rehearsals, server.streams.length]).toEqual([[], 3])
    server.snapshot({ now: Date.now() })
    server.snapshot({ now: Date.now() })
    await pass(0)
    expect(rehearsals).toEqual(['new'])
  })

  it('comes again after a break in the middle of a snapshot', async () => {
    server.last.send('event: snapshot\ndata: {"stage": 0, "st')
    await pass(0)
    server.last.cut()
    await pass(WAITS_MS[0])
    server.snapshot()
    await pass(0)
    expect(shown).toHaveLength(1)
  })

  it('comes again after any refusal but one, more and more seldom', async () => {
    server.opens = [503, 500, 'fails', 401, 403]
    server.last.cut()
    await pass(WAITS_MS[0] - 1)
    expect(server.opens).toHaveLength(5)
    await pass(1)
    expect(server.opens).toHaveLength(4)
    await pass(WAITS_MS[1])
    expect(server.opens).toHaveLength(3)
    await pass(60_000)
    expect(server.streams).toHaveLength(2)
    expect(overs).toEqual([])
    server.opens = [404]
    server.last.cut()
    await pass(600_000)
    expect(overs).toEqual(['gone'])
    expect(server.streams).toHaveLength(2)
  })

  it('takes a silent line for a dead one', async () => {
    server.snapshot()
    for (let time = 0; time < 5; time += 1) {
      await pass(SILENT_MS - 1000)
      server.last.send(': alive\n\n')
    }
    await pass(0)
    expect(server.streams).toHaveLength(1)
    await pass(SILENT_MS + WAITS_MS[0])
    expect(server.streams).toHaveLength(2)
  })

  it('asks for a snapshot at once when told to', async () => {
    source.refresh()
    await pass(0)
    expect(server.streams).toHaveLength(2)
    server.opens = ['fails', 'fails', 'fails', 'fails']
    source.refresh()
    await pass(WAITS_MS[0] + WAITS_MS[1] + WAITS_MS[2]) // it waits for long now
    source.refresh()
    await pass(0)
    expect(server.streams).toHaveLength(3)
  })

  it('asks for a new link at once, then more and more seldom', async () => {
    const asked: number[] = []
    for (let second = 0; second < 180; second += 1) {
      const before = server.streams.length
      source.send(failed('a', 'link'))
      source.send(failed('b', 'link'))
      server.last.send(': alive\n\n')
      await pass(1000)
      if (server.streams.length > before) asked.push(second)
    }
    expect(asked).toEqual([0, 5, 20, 50, 110, 170])
    expect(server.posts).toEqual([])
    await pass(600_000)
    const before = server.streams.length
    source.send(failed('a', 'link'))
    await pass(0)
    expect(server.streams.length).toBe(before + 1)
  })

  it.each(['elsewhere', 'revoked', 'deleted', 'closed'] as const)(
    'ends at the word "%s"',
    async (why) => {
      await begun()
      server.tell('end', { why })
      server.snapshot()
      await pass(600_000)
      expect(overs).toEqual([why])
      expect(shown).toHaveLength(2)
      expect(server.streams).toHaveLength(2)
    },
  )

  it('says that there are too many screens, and tries again', async () => {
    server.opens = [429]
    server.last.cut()
    await pass(WAITS_MS[0])
    expect(crowds).toEqual([false, true])
    await pass(30_000)
    expect(crowds).toEqual([false, true, false])
  })

  it('asks nothing more once it is closed', async () => {
    source.close()
    source.refresh()
    source.begin()
    await pass(600_000)
    expect(server.streams).toHaveLength(1)
    expect(overs).toEqual([])
  })
})

describe('the lines of the server', () => {
  const shown = (line: string): ScreenEvent => ({ type: 'shown', line })

  it('come as they are, and the words of them go in turn with the others', async () => {
    server.snapshot()
    server.tell('lines', { edge: 'mild', lines: [] })
    source.begin()
    await pass(50)
    expect(lines).toEqual([{ edge: 'mild', lines: [] }])
    source.send(started('a'))
    source.send(shown('one'))
    source.send({ type: 'unshown', line: 'two' })
    await pass(50)
    expect(server.queue).toEqual(['started a', 'shown one', 'unshown two'])
    expect(sessionStorage.getItem(`muxes.owed.${PARTY}`)).toBe('[]')
  })

  it('test_probe_MX_17_five_minutes_with_no_network: no word of a line is lost', async () => {
    server.snapshot()
    source.begin()
    await pass(50)
    server.breaks = Array<Way>(200).fill('before')
    for (const each of ['one', 'two', 'three']) {
      source.send(shown(each))
      source.send(position('a', 5))
      await pass(100_000)
    }
    expect(server.queue).toEqual([])
    // the page is loaded again, still with no network, and then the network is back
    source.close()
    const again = new ServerSource(API, PARTY, { over: () => {}, crowded: () => {} })
    again.listen({ snapshot() {}, skip() {}, rehearse() {}, lines() {} })
    await pass(0)
    server.snapshot()
    again.begin()
    await pass(1_000)
    expect(server.queue).toEqual([])
    server.breaks = ['after', 'after'] // an answer that is lost is no second word
    await pass(60_000)
    expect(server.queue).toEqual(['shown one', 'shown two', 'shown three'])
    expect(sessionStorage.getItem(`muxes.owed.${PARTY}`)).toBe('[]')
    again.close()
  })

  it('are owed by the party, and what is spoilt in the tab is nothing', async () => {
    for (const bad of ['{', 'null', '5', '[null, 5, {"type": "shown"}, {"line": "x"}]']) {
      sessionStorage.setItem(`muxes.owed.${PARTY}`, bad)
      const one = new ServerSource(API, PARTY, { over: () => {}, crowded: () => {} })
      expect((one as unknown as { words: unknown[] }).words).toEqual([])
    }
  })
})
