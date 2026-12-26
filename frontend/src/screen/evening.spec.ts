import { beforeEach, describe, expect, it, vi } from 'vitest'
import { Evening } from './evening'
import type { Entry, ScreenEvent } from './form'
import type { PlayerHooks, PlayerTrack } from './show/audio/player.js'

// The player by hand: what the sound does is for the probes in Chrome.
type Track = PlayerTrack & { entry: Entry }
interface Fake {
  hooks: PlayerHooks<Track>
  currentTrack: Track | null
  incoming: Track | null
  way: object | null
  sounding: { id: string; position: number; from: number } | null
  startedAt: number[]
  refuse: Error | null
}
const made = vi.hoisted(() => ({ player: null as unknown }))
vi.mock('./show/audio/player.js', () => ({
  AutoDjPlayer: class {
    currentTrack: Track | null = null
    incoming: Track | null = null
    way: object | null = {}
    analyser = null
    sounding = null
    position = 0
    get leavesAt() {
      return this.currentTrack?.analysis.mixPoint ?? 0
    }
    resting = false
    startedAt: number[] = []
    refuse: Error | null = null
    constructor(readonly hooks: PlayerHooks<Track>) {
      made.player = this
    }
    async start(track: Track, at: number) {
      if (this.refuse) throw this.refuse
      this.currentTrack = track
      this.startedAt.push(at)
      this.hooks.onStarted(track)
    }
    async ensureAudio() {}
    rest(on: boolean) {
      this.resting = on
    }
    leave() {}
    step() {}
    close() {}
  },
}))

const entry = (name: string, more: Partial<Entry> = {}): Entry => ({
  play: `play-${name}`,
  track: `track-${name}`,
  title: name,
  artist: '',
  said: `said ${name}`,
  guest: null,
  from: 3,
  to: 200,
  loudness: -10,
  link: `https://files.example.com/${name}`,
  file: `file-${name}`,
  grid: null,
  ...more,
})
const look = { flies: 'plain', scene: 'plain', light: 'off' }
const snapshot = (version: number, next: Entry[], more = {}) => ({
  version,
  state: 'live',
  look,
  playing: null,
  next,
  ...more,
})

let sent: ScreenEvent[]
let refused: number
let evening: Evening
let player: Fake

beforeEach(() => {
  vi.stubGlobal('fetch', async () => new Response('sound'))
  sent = []
  refused = 0
  evening = new Evening({
    send: (event) => sent.push(event),
    now: () => {},
    midnight: () => {},
    look: () => {},
    invite: () => {},
    changed: () => {},
    refused: () => refused++,
  })
  player = made.player as Fake
})

const said = (): string[] =>
  sent.map((event) =>
    'play' in event
      ? `${event.type} ${event.play}${'why' in event ? ` ${event.why}` : ''}`
      : event.type,
  )

describe('the evening', () => {
  it('begins from the start of the sound, before the hours of the party too', async () => {
    evening.begin()
    expect(evening.view().trouble).toBe('nothing')
    evening.receive(snapshot(1, [entry('a')], { state: 'upcoming' }))
    expect(evening.view().trouble).toBe('loading')
    await vi.waitFor(() => expect(said()).toEqual(['started play-a']))
    expect(player.startedAt).toEqual([3])
    expect(evening.view()).toMatchObject({ next: null, length: 100, trouble: null })
  })

  it('takes up what the server has for sounding, once', async () => {
    evening.receive(snapshot(1, [entry('b')], { playing: { ...entry('a'), second: 70 } }))
    evening.begin()
    await vi.waitFor(() => expect(said()).toEqual(['started play-a']))
    expect(player.startedAt).toEqual([70])
    expect(player.currentTrack?.analysis.mixPoint).toBe(103) // what is left of its hundred
    evening.receive(snapshot(2, [entry('b')], { playing: { ...entry('c'), second: 9 } }))
    expect(evening.view().next?.title).toBe('b')
  })

  it('does not take up what is over, skipped, or of a party that is over', async () => {
    evening.receive(snapshot(1, [], { playing: { ...entry('a'), second: 199.5 } }))
    evening.receive(snapshot(2, [], { playing: { ...entry('b'), second: 20 } }))
    evening.skip('play-b')
    evening.begin()
    evening.receive(
      snapshot(3, [entry('d')], { state: 'ended', playing: { ...entry('c'), second: 20 } }),
    )
    await new Promise((done) => setTimeout(done, 30))
    expect(said()).toEqual(['finished play-a'])
    expect(evening.view().trouble).toBe('ended')
  })

  it('plays the same track twice, for it is two playings', async () => {
    evening.receive(snapshot(1, [entry('a'), entry('a', { play: 'again' })]))
    evening.begin()
    await vi.waitFor(() => expect(said()).toEqual(['started play-a']))
    expect(player.hooks.getNextTrack()?.id).toBe('again')
    expect(player.hooks.getNextTrack()?.url).toBe(player.currentTrack?.url)
  })

  it('begins nothing while midnight has its silence, and goes on after it', async () => {
    evening.rest(true)
    evening.receive(snapshot(1, [entry('a')]))
    evening.begin()
    await new Promise((done) => setTimeout(done, 30))
    expect(sent).toEqual([])
    evening.rest(false)
    await vi.waitFor(() => expect(said()).toEqual(['started play-a']))
  })

  it('asks for a press again when the browser refuses the sound', async () => {
    player.refuse = new DOMException('no', 'NotAllowedError')
    evening.receive(snapshot(1, [entry('a')]))
    evening.begin()
    await vi.waitFor(() => expect(refused).toBe(1))
    expect(sent).toEqual([])
    player.refuse = null
    evening.begin()
    await vi.waitFor(() => expect(said()).toEqual(['started play-a']))
  })

  it('goes to the following one when the first does not play', async () => {
    player.refuse = new DOMException('no', 'NotSupportedError')
    evening.receive(snapshot(1, [entry('a'), entry('b')]))
    evening.begin()
    await vi.waitFor(() => expect(said()).toEqual(['failed play-a file', 'failed play-b file']))
    evening.receive(snapshot(2, [entry('a'), entry('b')]))
    expect(evening.view().next).toBeNull()
  })

  it('knows what is heard, and what is here to follow it', async () => {
    const next = [entry('b'), entry('c')]
    expect(evening.heard).toBeNull()
    evening.receive(snapshot(1, [entry('a')], { stage: 3 }))
    evening.begin()
    await vi.waitFor(() => expect(said()).toEqual(['started play-a']))
    evening.receive(snapshot(2, next, { stage: 3, winter: true }))
    expect(evening.season).toMatchObject({ winter: true, half: 1 })
    expect(evening.heard).toBeNull()
    player.sounding = { id: 'play-a', position: 13, from: 3 }
    const b = { play: 'play-b', said: 'said b' }
    await vi.waitFor(() =>
      expect(evening.heard).toEqual({
        play: 'play-a',
        said: 'said a',
        guest: null,
        second: 10,
        next: b,
      }),
    )
    player.incoming = { ...(player.currentTrack as Track), id: 'play-c', entry: entry('c') }
    expect(evening.heard?.next?.play).toBe('play-c') // it is on its way already
    player.sounding = { id: 'play-c', position: 4, from: 3 }
    expect(evening.heard).toMatchObject({ play: 'play-c', second: 1, next: b })
    player.way = null // the browser took the sound away
    expect(evening.heard).toBeNull()
  })

  it('says nothing of a next one that is the same, or is not brought yet', async () => {
    evening.receive(snapshot(1, [entry('a'), entry('a', { play: 'again' }), entry('b')]))
    evening.begin()
    await vi.waitFor(() => expect(said()).toEqual(['started play-a']))
    player.sounding = { id: 'play-a', position: 13, from: 3 }
    expect(evening.heard?.next).toBeNull()
    vi.stubGlobal('fetch', () => new Promise(() => {}))
    evening.receive(snapshot(2, [entry('late')]))
    expect(evening.view().next?.play).toBe('play-late')
    expect(evening.heard?.next).toBeNull()
  })

  // 120 beats a minute, a phrase of eight bars
  const grid = {
    ...{ firstBeat: 0.5, beatInterval: 0.5, downbeat: 0.5, barInterval: 2 },
    ...{ phraseAnchor: 0.5, phraseInterval: 16 },
    ...{ inBorders: [0.5, 16.5, 32.5], outBorders: [80.5, 96.5] },
  }

  it('gives a track its hundred seconds from where it was mixed in, after a reload too', async () => {
    const playing = { ...entry('a', { grid }), second: 70 }
    evening.receive(snapshot(1, [], { playing }))
    evening.begin()
    await vi.waitFor(() => expect(said()).toEqual(['started play-a']))
    expect(player.startedAt).toEqual([70])
    expect(player.currentTrack?.analysis).toMatchObject({ cueIn: 16.5, mixPoint: 116.5 })
  })

  it('lets a file go with its own borders and grid until the better one is here', async () => {
    const bodies = new Map<string, (value: Response) => void>()
    vi.stubGlobal('fetch', (link: string) => new Promise((done) => bodies.set(link, done)))
    const come = (name: string): void =>
      bodies.get(`https://files.example.com/${name}`)?.(new Response(name))
    const old = entry('b', { from: 5 })
    const better = {
      ...old,
      from: 0,
      file: 'better',
      grid,
      link: 'https://files.example.com/better',
    }
    const next = (): Track | null => player.hooks.getNextTrack()
    evening.receive(snapshot(1, [old]))
    expect(next()).toBeNull()
    come('b')
    await vi.waitFor(() => expect(next()?.analysis).toMatchObject({ cueIn: 5, grid: null }))
    const { url } = next() as Track
    evening.receive(snapshot(2, [better]))
    expect(next()).toMatchObject({ url, analysis: { cueIn: 5, grid: null } })
    come('better')
    await vi.waitFor(() => expect(next()?.analysis).toMatchObject({ cueIn: 0, grid }))
    expect(next()?.url).not.toBe(url)
    expect(next()?.id).toBe('play-b')
  })

  it('keeps the file it has when the better one is not there', async () => {
    evening.receive(snapshot(1, [entry('b')]))
    await vi.waitFor(() => expect(player.hooks.getNextTrack()).not.toBeNull())
    const gone = vi.fn(async () => new Response('no', { status: 404 }))
    vi.stubGlobal('fetch', gone)
    evening.receive(snapshot(2, [entry('b', { file: 'better', link: 'https://x.example.com/2' })]))
    await vi.waitFor(() => expect(gone).toHaveBeenCalled())
    await new Promise((done) => setTimeout(done, 20))
    expect(player.hooks.getNextTrack()?.id).toBe('play-b')
    expect(sent).toEqual([])
  })

  it('tells of an entry that came broken once, and never of one that sounds', async () => {
    const broken = { ...entry('b'), to: 1 }
    evening.receive(snapshot(1, [entry('a'), broken]))
    evening.receive(snapshot(2, [entry('a'), broken]))
    evening.begin()
    await vi.waitFor(() => expect(said()).toEqual(['failed play-b file', 'started play-a']))
    evening.receive(snapshot(3, [], { playing: { ...entry('a'), to: 1, second: 2 } }))
    expect(said()).toHaveLength(2)
  })
})
