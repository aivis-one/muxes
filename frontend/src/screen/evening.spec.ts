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
  sounding: { id: string; position: number } | null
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
  from: 3,
  to: 200,
  loudness: -10,
  link: `https://files.example.com/${name}`,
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
  sent.map((event) => `${event.type} ${event.play}${'why' in event ? ` ${event.why}` : ''}`)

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
    player.sounding = { id: 'play-a', position: 13 }
    const b = { play: 'play-b', said: 'said b' }
    await vi.waitFor(() =>
      expect(evening.heard).toEqual({ play: 'play-a', said: 'said a', second: 10, next: b }),
    )
    player.incoming = { ...(player.currentTrack as Track), id: 'play-c', entry: entry('c') }
    expect(evening.heard?.next?.play).toBe('play-c') // it is on its way already
    player.sounding = { id: 'play-c', position: 4 }
    expect(evening.heard).toMatchObject({ play: 'play-c', second: 1, next: b })
    player.way = null // the browser took the sound away
    expect(evening.heard).toBeNull()
  })

  it('says nothing of a next one that is the same, or is not brought yet', async () => {
    evening.receive(snapshot(1, [entry('a'), entry('a', { play: 'again' }), entry('b')]))
    evening.begin()
    await vi.waitFor(() => expect(said()).toEqual(['started play-a']))
    player.sounding = { id: 'play-a', position: 13 }
    expect(evening.heard?.next).toBeNull()
    vi.stubGlobal('fetch', () => new Promise(() => {}))
    evening.receive(snapshot(2, [entry('late')]))
    expect(evening.view().next?.play).toBe('play-late')
    expect(evening.heard?.next).toBeNull()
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
