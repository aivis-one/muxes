import { afterEach, describe, expect, it } from 'vitest'
import { Bench } from './bench'
import { db, tenthsOf } from './loudness'
import { begin, heard, made } from './pair'

let bench: Bench
afterEach(() => bench?.close())

interface Deck {
  playing: boolean
  rate: number
  at: number
}

// The rockets crackle in the same bands as the music, so the decks are asked, not the sound.
const decks = (): Promise<Deck[]> =>
  bench.page.evaluate(() =>
    (window as unknown as { decks: HTMLAudioElement[] }).decks.map((audio) => ({
      playing: !audio.paused,
      rate: audio.playbackRate,
      at: audio.currentTime,
    })),
  )

describe('midnight and the mix on the beat', () => {
  // The first track is left from its second 88.5 to 104.5, and the next one runs in for four
  // seconds before that. The music is let be five seconds after the command, and is back forty seconds after it.
  it.each([
    ['is loaded', 65, 0, false],
    ['runs in', 81, 0, false],
    ['comes in', 80, 10, true],
    ['goes back to its tempo', 80, 25, true],
  ])('test_probe_MX_23_midnight: the next track %s', async (name, second, wait, over) => {
    bench = await Bench.open({ webgl: false, tap: true, silent: true })
    await bench.page.evaluate(() => {
      const all: HTMLAudioElement[] = []
      const { Audio } = window
      Object.assign(window, {
        decks: all,
        Audio: function () {
          const made = new Audio()
          all.push(made)
          return made
        },
      })
    })
    const a = made(bench, 'a', { bpm: 120, tick: 'low' })
    const b = made(bench, 'b', { bpm: 124, tick: 'high' })
    await begin(bench, a, second, [b, made(bench, 'c', { bpm: 90, tick: 'high' })])
    await bench.pause(wait * 1000)
    await bench.rehearse('one')
    await bench.pause(12_000)
    const still = await decks()
    expect(still.map(({ playing }) => playing)).toEqual([false, false])
    expect(still.map(({ rate }) => rate)).toEqual([1, 1])
    expect(still[0]?.at === 0).toBe(over) // which place it was
    const story = (over ? [a, b] : [a]).map(({ play }) => `started ${play}`)
    await bench.pause(29_500)
    expect(await bench.story()).toEqual(story)
    const now = await decks()
    const [one, other] = over ? [now[1], now[0]] : [now[0], now[1]]
    console.log(`${name}: ${JSON.stringify(now)}`)
    // it goes on from the very place it stood at, by itself or into the next one again
    expect(one).toMatchObject({ playing: true, rate: 1 })
    const waited = (one?.at ?? 0) - Math.max(...still.map(({ at }) => at))
    expect(waited).toBeGreaterThan(0)
    expect(waited).toBeLessThan(4)
    if (over) expect(other?.playing).toBe(false)
    const { parts, rate } = await heard(bench, `midnight-${name.replaceAll(' ', '-')}`)
    const end = tenthsOf(parts, rate).slice(-10)
    expect(Math.max(...end.map((energy) => db(energy ?? 0)))).toBeGreaterThan(-40)
  })
})
