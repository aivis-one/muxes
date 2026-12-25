import { describe, expect, it } from 'vitest'
import { analysisFor } from './show/audio/logic.js'
import { AutoDjPlayer, type PlayerTrack } from './show/audio/player.js'
import { createPulse } from './show/stage/club.js'

describe('the time of a track', () => {
  it.each([
    [{ from: 0, to: 3600 }, 100, 8], // an hour: a hundred seconds of it
    [{ from: 4, to: 180 }, 104, 8],
    [{ from: 0, to: 108 }, 100, 8],
    [{ from: 0, to: 60 }, 52, 8], // a short one, to its end
    [{ from: 2, to: 7 }, 4.5, 2.5], // a very short one gives half of itself
  ])('%j is left at %d, for %d s', (sound, mixPoint, mixable) => {
    expect(analysisFor({ ...sound, loudness: -14 })).toMatchObject({ mixPoint, mixable })
  })
})

describe('the player', () => {
  const track = (id: string, to: number): PlayerTrack => ({
    id,
    url: id,
    analysis: analysisFor({ from: 0, to, loudness: -14 }),
  })
  function at(position: number, next: PlayerTrack | null, resting = false) {
    const did: string[] = []
    const player = new AutoDjPlayer({
      getNextTrack: () => next,
      onStarted: () => {},
      onFailed: () => {},
      onFinished: (over) => did.push(`${over.id} is over`),
      onProgress: () => {},
    })
    const inside = {
      currentTrack: track('a', 3600),
      decks: [{ audio: { currentTime: position, error: null, ended: false } }],
      transitionTo: ({ id }: PlayerTrack) => did.push(`to ${id}`),
      empty: () => {},
      resting,
    }
    Object.assign(player, inside)
    player.step()
    return did
  }

  it('goes on in its time, and stays where there is nowhere to go', () => {
    const next = track('b', 60)
    expect(at(99, next)).toEqual([])
    expect(at(101, next)).toEqual(['to b'])
    expect(at(101, null)).toEqual([])
    expect(at(3601, null)).toEqual(['a is over'])
    expect(at(3601, next)).toEqual(['to b'])
    // in the silence of midnight neither
    expect(at(101, next, true)).toEqual([])
    expect(at(3601, null, true)).toEqual([])
  })

  it.each([
    [-14, 1],
    [-20, 1.995],
    [-8, 0.501],
    [-40, 3.981], // no more than 12 dB up
    [-60, 3.981],
  ])('brings %d LUFS to the level of the evening', (loudness, gain) => {
    const { computeTrim } = AutoDjPlayer.prototype as unknown as {
      computeTrim(analysis: { loudnessLufs: number }): number
    }
    expect(computeTrim({ loudnessLufs: loudness })).toBeCloseTo(gain, 3)
  })
})

describe('the pulse of the light', () => {
  it('rises no more than three times a second, however fast the kicks are', () => {
    const pulse = createPulse()
    const rises: number[] = []
    let last = 0
    for (let i = 0; i < 600; i++) {
      const value = pulse(1 / 60, i % 6 < 2 ? 1 : 0) // ten a second
      if (value > last) rises.push(i / 60)
      last = value
    }
    expect(rises.length).toBeGreaterThan(20)
    for (const from of rises) {
      expect(rises.filter((t) => t >= from && t < from + 1).length).toBeLessThanOrEqual(3)
    }
  })

  it('has its turns wider apart beside the fireworks', () => {
    const pulse = createPulse()
    pulse.apart(0.4)
    expect(pulse.ready()).toBe(true)
    pulse(0.39, 0)
    expect(pulse.ready()).toBe(false)
    expect(pulse(0.005, 1)).toBeLessThan(0.1)
    pulse(0.01, 0)
    expect(pulse.ready()).toBe(true)
    pulse.apart()
    pulse(0.35, 0)
    expect(pulse.ready()).toBe(true)
    // and none at all while the digits count: neither a kick nor a window of the director
    pulse.apart(Infinity)
    pulse(9, 0)
    expect([pulse.ready(), pulse.since()]).toEqual([false, 0])
    expect(pulse(0.01, 1)).toBeLessThan(0.1)
  })

  it('counts a change of the whole picture as a rise', () => {
    const pulse = createPulse()
    expect(pulse.ready()).toBe(true)
    pulse(0.2, 0)
    expect(pulse.ready()).toBe(false)
    expect(pulse(0.01, 1)).toBeLessThan(0.1)
    pulse(0.2, 0)
    expect(pulse.ready()).toBe(true)
  })
})
