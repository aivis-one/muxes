import { readFileSync } from 'node:fs'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Grid, Piece } from './form'
import {
  MATCH_TOLERANCE,
  analysisFor,
  beatPlan,
  entryOf,
  phaseError,
  correctedRate,
} from './show/audio/logic.js'
import { AutoDjPlayer, type PlayerTrack } from './show/audio/player.js'
import { beatGrid } from './show/stage/grid.js'

// The mix on the beat with no sound: the decks are clocks. How it sounds is for the probes.

const borders = (beat: number, first: number, to: number, beats = 16): number[] => {
  const all: number[] = []
  for (let at = first; at + 32 * beat <= to; at += beats * beat) all.push(at)
  return all
}
function gridAt(bpm: number, more: Partial<Piece> = {}, to = 200): Piece {
  const beat = 60 / bpm
  return {
    ...{ firstBeat: 0.5, beatInterval: beat, downbeat: 0.5, barInterval: 4 * beat },
    ...{ phraseAnchor: 0.5, phraseInterval: 16 * beat },
    ...{ inBorders: borders(beat, 0.5, to), outBorders: borders(beat, 0.5, to) },
    ...more,
  }
}
const sound = (grid: Grid | null, from = 0, to = 200) =>
  analysisFor({ from, to, loudness: -14, grid })

describe('the plan of a pair', () => {
  const plan = (a: Grid | null, b: Grid | null, at = 10) => beatPlan(sound(a), sound(b), at)

  it('leaves by a phrase near its time, and keeps its own tempo', () => {
    const found = plan(gridAt(120), gridAt(124))
    // phrases of eight seconds from 0.5: the overlap of 16 s ends nearest to a hundred
    expect(found).toMatchObject({ exitAt: 80.5, length: 16, preroll: 4 })
    expect(found?.rate).toBeCloseTo(120 / 124, 6)
    // with 0.5 s before the first border there is no room to find the beat: the next one
    expect(found?.entryAt).toBeCloseTo(0.5 + (16 * 60) / 124, 6)
  })

  it.each([
    [128, 64, 1],
    [64, 128, 1],
    [120, 113.21, 1.05997],
    [100, 106, 0.9434],
    [106, 100, 1.06], // the very edge
  ])('%d to %d goes at %d', (a, b, rate) => {
    expect(plan(gridAt(a), gridAt(b))?.rate).toBeCloseTo(rate, 3)
  })

  it.each([
    [120, 150],
    [100, 94.2],
    [94, 100.2],
  ])('%d to %d is too far', (a, b) => {
    expect(plan(gridAt(a), gridAt(b))).toBeNull()
  })

  // One table for the screen and for the server, which puts the queue in order by the same rule
  // (backend/app/queue/tempo.py). The grid is rounded as the server keeps it.
  const { tolerance, pairs } = JSON.parse(
    readFileSync('../backend/tests/tempo_pairs.json', 'utf-8'),
  ) as {
    tolerance: number
    pairs: { what: string; leave: number | null; enter: number | null; joins: boolean }[]
  }

  it('has the tolerance of the server', () => {
    expect(MATCH_TOLERANCE).toBe(tolerance)
    expect(pairs.length).toBeGreaterThan(15)
  })

  it.each(pairs)('$what: $leave to $enter -- $joins', ({ leave, enter, joins }) => {
    const track = (bpm: number | null) => {
      if (bpm === null) return null
      const found = gridAt(bpm, {}, 400)
      return { ...found, beatInterval: Math.round(found.beatInterval * 1e6) / 1e6 }
    }
    const long = (bpm: number | null) => sound(track(bpm), 0, 400)
    expect(beatPlan(long(leave), long(enter), 10) !== null).toBe(joins)
  })

  it('is none without what it needs', () => {
    const good = gridAt(120)
    expect(plan(null, good)).toBeNull()
    expect(plan(good, null)).toBeNull()
    expect(plan(good, { ...good, inBorders: [] })).toBeNull()
    expect(plan({ ...good, outBorders: [] }, good)).toBeNull()
    expect(plan({ ...good, outBorders: [20.5, 59, 116] }, good)).toBeNull() // not in its time
    expect(plan(good, { ...good, inBorders: [0.5, 95] })).toBeNull()
    expect(beatPlan(sound(good, 0, 99), sound(good), 1)).toBeNull() // short ones
    expect(beatPlan(sound(good), sound(good, 0, 99), 1)).toBeNull()
  })

  it('is of the border that is ahead yet', () => {
    const good = gridAt(120)
    expect(plan(good, good, 75.2)?.exitAt).toBe(88.5)
    expect(plan(good, good, 109)).toBeNull()
  })

  it('goes by the stretches of an uneven track', () => {
    const uneven = { entry: gridAt(90), exit: gridAt(120, { outBorders: [70] }) }
    expect(plan(uneven, gridAt(120))?.exitAt).toBe(70)
    expect(plan(gridAt(90), uneven)?.rate).toBe(1)
    expect(plan(gridAt(90), { ...uneven, entry: null })).toBeNull()
    expect(entryOf(sound(uneven))).toBeCloseTo(0.5 + 16 / 1.5, 6)
  })

  it('holds the beat by the sound, which a stretched track plays ahead of its time', () => {
    const found = plan(gridAt(120), gridAt(124))
    if (!found) throw new Error('a plan')
    const { exitAt, entryAt, rate } = found
    expect(phaseError(found, exitAt + 1, entryAt + rate)).toBeCloseTo(0.016, 6)
    expect(phaseError({ ...found, rate: 1 }, exitAt + 1, entryAt + 1.1)).toBeCloseTo(0.1, 6)
    expect(correctedRate(found, 0.006, 0.08)).toBeCloseTo(rate * 0.99, 6)
    expect(correctedRate(found, -5, 0.015)).toBeCloseTo(rate * 1.015, 6)
  })
})

describe('the place in the grid', () => {
  it('counts beats, bars and phrases', () => {
    const { beat, bar, phrase } = beatGrid(gridAt(120), 17.25) ?? {}
    expect(beat).toEqual({ index: 33, phase: 0.5 })
    expect(bar).toEqual({ index: 8, phase: 0.375 })
    expect(phrase).toEqual({ index: 2, phase: 0.09375 })
    expect(beatGrid(null, 5)).toBeNull()
    expect(beatGrid({ entry: gridAt(120), exit: null }, 5)).toBeNull()
  })
})

// --- the player, on decks that are clocks ------------------------------------------------

const seconds = (): number => performance.now() / 1000

class Param {
  value = 0
  cancelScheduledValues() {}
  setValueAtTime(value: number) {
    this.value = value
  }
  setTargetAtTime() {}
  setValueCurveAtTime() {}
  linearRampToValueAtTime(value: number) {
    this.value = value
  }
}

class Clock {
  src = ''
  paused = true
  ended = false
  error: unknown = null
  seeking = false
  readyState = 4
  refuse = false
  private rate = 1
  private at = 0
  private since = 0
  get currentTime(): number {
    return this.paused ? this.at : this.at + (seconds() - this.since) * this.rate
  }
  set currentTime(value: number) {
    this.at = value
    this.since = seconds()
  }
  get playbackRate(): number {
    return this.rate
  }
  set playbackRate(value: number) {
    this.currentTime = this.currentTime + 0
    this.rate = value
  }
  async play() {
    if (this.refuse) throw new DOMException('no', 'NotSupportedError')
    if (this.paused) this.since = seconds()
    this.paused = false
  }
  pause() {
    this.currentTime = this.currentTime + 0
    this.paused = true
  }
  removeAttribute() {
    this.src = ''
  }
  load() {}
}

interface Deck {
  audio: Clock
  gain: { gain: Param }
}

describe('the mix on the beat', () => {
  let queue: PlayerTrack[]
  let told: string[]
  let player: AutoDjPlayer<PlayerTrack>
  let decks: Deck[]
  const track = (id: string, bpm = 120, to = 200): PlayerTrack => ({
    id,
    url: `blob:${id}`,
    analysis: sound(gridAt(bpm, {}, to), 0, to),
  })
  const rates = (): number[] => decks.map(({ audio }) => audio.playbackRate)
  const playing = (): string[] => decks.filter((d) => !d.audio.paused).map((d) => d.audio.src)
  const pass = (s: number) => vi.advanceTimersByTimeAsync(s * 1000)

  // The first track sounds from its second `at`; with the plan of 120 and 124 it is loaded
  // for at 55.5, runs in from 76.5 and is left from 80.5 to 96.5.
  async function begin(at: number, ...next: PlayerTrack[]): Promise<void> {
    queue = next
    await player.start(track('a'), at)
  }

  beforeEach(() => {
    vi.useFakeTimers()
    vi.stubGlobal('window', globalThis)
    told = []
    player = new AutoDjPlayer<PlayerTrack>({
      getNextTrack: () => queue[0] ?? null,
      onStarted: ({ id }) => {
        told.push(`started ${id}`)
        queue = queue.filter((each) => each.id !== id)
      },
      onFailed: ({ id }) => {
        told.push(`failed ${id}`)
        queue = queue.filter((each) => each.id !== id)
      },
      onFinished: ({ id }) => void told.push(`finished ${id}`),
      onProgress: () => {},
    })
    decks = [0, 1].map(() => ({
      audio: new Clock(),
      low: { gain: new Param() },
      trim: { gain: new Param() },
      gain: { gain: new Param() },
      rate: 1,
      glideTimer: null,
    }))
    const context = {
      state: 'running',
      get currentTime() {
        return seconds()
      },
      close: async () => {},
    }
    Object.assign(player, { context, decks })
  })
  afterEach(() => {
    player.close()
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  const FASTER = 120 / 124

  it('goes into the next track on the beat, and gives it its own tempo back', async () => {
    await begin(50, track('b', 124))
    expect(player.leavesAt).toBe(100)
    await pass(1)
    expect(player.leavesAt).toBe(80.5)
    await pass(5) // loaded, silent
    expect(decks[1]?.audio.src).toBe('blob:b')
    expect(playing()).toEqual(['blob:a'])
    await pass(21) // 77: it runs in, unheard
    expect(playing()).toEqual(['blob:a', 'blob:b'])
    expect(told).toEqual(['started a'])
    await pass(5) // 82
    expect(told).toEqual(['started a', 'started b'])
    expect(rates()[0]).toBe(1)
    expect(rates()[1]).toBeCloseTo(FASTER, 1)
    const [a, b] = decks.map(({ audio }) => audio.currentTime) as [number, number]
    const entry = 0.5 + (16 * 60) / 124
    // behind by the 16 ms that its sound is ahead of its time
    expect((b - entry) / FASTER - (a - 80.5)).toBeCloseTo(-0.016, 2)
    expect(player.sounding).toMatchObject({ id: 'b', from: entry })
    await pass(15) // 97
    expect(player.currentTrack?.id).toBe('b')
    expect(playing()).toEqual(['blob:b'])
    // its hundred seconds are from where it came in
    expect(player.currentTrack?.analysis.mixPoint).toBeCloseTo(entry + 100, 6)
    expect(rates()[1]).toBeLessThan(1)
    await pass(13)
    expect(rates()).toEqual([1, 1])
    expect(told).toHaveLength(2)
  })

  it('tells the place by the file, whatever the tempo is', async () => {
    await begin(75, track('b', 124))
    const entry = 0.5 + (16 * 60) / 124
    await pass(15) // 88.5 is where it is left now: 75 is too late for 80.5
    const before = player.sounding?.position as number
    expect(before - entry).toBeCloseTo(1.5 * FASTER, 1)
    await pass(4)
    expect((player.sounding?.position as number) - before).toBeCloseTo(4 * FASTER, 1)
  })

  // the three places before the overlap: nothing of the next track is heard
  describe.each([
    ['before it is loaded', 52],
    ['when it is loaded', 60],
    ['while it runs in', 78],
  ])('%s', (_, at) => {
    beforeEach(async () => {
      await begin(50, track('b', 124), track('c', 118))
      await pass(at - 50)
      expect(told).toEqual(['started a'])
    })

    it('another next one is taken in its place', async () => {
      queue = [track('c', 118)]
      await pass(0.5)
      expect(decks[1]?.audio.src === 'blob:b').toBe(false)
      expect(rates()[0]).toBe(1)
      await pass(48)
      expect(told).toEqual(['started a', 'started c'])
      await pass(20)
      expect(playing()).toEqual(['blob:c'])
    })

    it('no next one leaves the track alone', async () => {
      queue = []
      await pass(0.5)
      expect(playing()).toEqual(['blob:a'])
      await pass(40)
      expect([playing(), rates()]).toEqual([['blob:a'], [1, 1]])
    })

    it('a skip fades at once, plainly', async () => {
      player.leave('a')
      await pass(0.1)
      expect(told).toEqual(['started a', 'started b'])
      expect(rates()).toEqual([1, 1])
      await pass(9)
      expect(playing()).toEqual(['blob:b'])
      expect(decks[1]?.audio.currentTime).toBeCloseTo(9.1, 1)
    })

    it('midnight stops all, and the track goes on after it', async () => {
      player.rest(true)
      await pass(30)
      expect(playing()).toEqual([])
      player.rest(false)
      await pass(0.1)
      expect(playing()[0]).toBe('blob:a')
      expect(told).toEqual(['started a'])
      expect(decks[0]?.audio.currentTime).toBeCloseTo(at + 0.1, 1)
      await pass(60)
      expect(told).toEqual(['started a', 'started b'])
      expect(playing()).toEqual(['blob:b'])
    })

    it('the end of the page leaves no timer', () => {
      player.close()
      expect(vi.getTimerCount()).toBe(0)
      expect(playing()).toEqual([])
    })
  })

  describe('in the overlap', () => {
    beforeEach(async () => {
      await begin(50, track('b', 124), track('c', 118))
      await pass(35) // 85
      expect(told).toEqual(['started a', 'started b'])
    })

    it('what is next now changes nothing', async () => {
      queue = [track('d')]
      await pass(5)
      expect(playing()).toEqual(['blob:a', 'blob:b'])
      await pass(8)
      expect(playing()).toEqual(['blob:b'])
      expect(told).toHaveLength(2)
    })

    it('a skip of the track that goes out is nothing', async () => {
      player.leave('a')
      await pass(5)
      expect(playing()).toEqual(['blob:a', 'blob:b'])
    })

    it('a skip of the one that comes is not kept waiting', async () => {
      player.leave('b')
      player.leave('b')
      await pass(1.9)
      expect(told).toHaveLength(2)
      await pass(0.3)
      expect(told).toEqual(['started a', 'started b', 'started c'])
      await pass(9)
      expect(playing()).toEqual(['blob:c'])
      expect(rates()).toEqual([1, 1])
    })

    it('midnight ends it, and the new track goes on from its place', async () => {
      player.rest(true)
      expect(playing()).toEqual([])
      expect(player.currentTrack?.id).toBe('b')
      const { position } = player
      await pass(60)
      expect(player.position).toBe(position)
      player.rest(false)
      await pass(1)
      expect([playing(), rates()]).toEqual([['blob:b'], [1, 1]])
      expect(told).toHaveLength(2)
    })

    it('an outgoing file that breaks leaves the new track alone', async () => {
      const [a] = decks as [Deck, Deck]
      a.audio.error = {}
      const { handleDeckError } = player as never as { handleDeckError(deck: Deck): void }
      handleDeckError.call(player, a)
      expect(playing()).toEqual(['blob:b'])
      await pass(13)
      expect(rates()).toEqual([1, 1])
    })

    it('an incoming file that breaks gives the outgoing track back whole', async () => {
      const [a, b] = decks as [Deck, Deck]
      a.gain.gain.value = 0.3
      const { handleDeckError } = player as never as { handleDeckError(deck: Deck): void }
      handleDeckError.call(player, b)
      expect(told).toEqual(['started a', 'started b', 'failed b'])
      expect(playing()).toEqual(['blob:a'])
      expect(a.gain.gain.value).toBe(1)
      expect(rates()).toEqual([1, 1])
      await pass(30)
      expect(told.at(-1)).toBe('started c')
    })

    it('two that have come apart are not left to beat so', async () => {
      const [, b] = decks as [Deck, Deck]
      b.audio.currentTime += 1
      await pass(2.2)
      expect(playing()).toEqual(['blob:b'])
    })

    it('the end of the page leaves no timer', () => {
      player.close()
      expect(vi.getTimerCount()).toBe(0)
    })
  })

  it('midnight while the tempo comes back leaves it at its own', async () => {
    await begin(50, track('b', 124))
    await pass(50)
    expect(rates()[1]).toBeLessThan(1)
    player.rest(true)
    player.rest(false)
    await pass(1)
    expect([playing(), rates()]).toEqual([['blob:b'], [1, 1]])
  })

  it('a skip while the tempo comes back fades on', async () => {
    await begin(50, track('b', 124), track('c'))
    await pass(50)
    player.leave('b')
    await pass(9)
    expect(told.at(-1)).toBe('started c')
    expect([playing(), rates()]).toEqual([['blob:c'], [1, 1]])
  })

  it('twenty tracks, with a grid and without, have no silence and no third', async () => {
    const plain = (id: string, to: number): PlayerTrack => ({
      ...{ id, url: `blob:${id}` },
      analysis: sound(null, 0, to),
    })
    const tempos = [
      120, 124, 0, 122, 118, 61, 120, 0, 0, 90, 93, 150, 128, 64, 126, 0, 121, 120, 119,
    ]
    const order = tempos.map((bpm, i) =>
      bpm ? track(`t${i}`, bpm, 150 + i) : plain(`t${i}`, 20 + i * 12),
    )
    await begin(0, ...order)
    let [quiet, together, steps] = [0, 0, 0]
    while (!told.includes('finished t18')) {
      await pass(0.5)
      if (told.includes('finished t18')) break
      const sounding = decks.filter((d) => !d.audio.paused)
      if (sounding.length === 0) quiet++
      if (sounding.length === 2) together++
      for (const { audio } of sounding) expect(Math.abs(audio.playbackRate - 1)).toBeLessThan(0.14)
      if (++steps > 8000) throw new Error(told.join())
    }
    expect(quiet).toBe(0)
    expect(told).toEqual(['started a', ...order.map(({ id }) => `started ${id}`), 'finished t18'])
    expect(together * 0.5).toBeGreaterThan(19 * 7)
    expect(steps / 2 / 60).toBeGreaterThan(20)
    expect(rates()).toEqual([1, 1])
  })

  it('a file that is not ready by its time fades plainly', async () => {
    await begin(50, track('b', 124))
    await pass(7)
    ;(decks[1] as Deck).audio.readyState = 1
    await pass(30) // 87
    expect(told).toHaveLength(1)
    ;(decks[1] as Deck).audio.readyState = 4
    await pass(14)
    expect(told).toEqual(['started a', 'started b'])
    expect(rates()).toEqual([1, 1])
  })

  it('a file that does not start is tried once more, and told of', async () => {
    await begin(50, track('b', 124), track('c', 90))
    ;(decks[1] as Deck).audio.refuse = true
    await pass(49)
    expect(told).toEqual(['started a'])
    await pass(1.5)
    expect(told).toEqual(['started a', 'failed b', 'failed c'])
    expect(playing()).toEqual(['blob:a'])
  })

  it('the same track with another file is another pair', async () => {
    await begin(50, track('b', 124))
    await pass(10)
    queue = [{ ...track('b', 122), url: 'blob:better' }]
    await pass(1)
    expect(decks[1]?.audio.src).toBe('blob:better')
    expect(rates()[1]).toBeCloseTo(120 / 122, 6)
  })
})
