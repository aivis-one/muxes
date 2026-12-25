import { writeFileSync } from 'node:fs'
import { afterEach, describe, expect, it } from 'vitest'
import { Bench } from './bench'
import { db, faults, tenthsOf, type Part } from './loudness'
import { noise, wav } from './tones'

let bench: Bench
afterEach(() => bench?.close())

async function heard(): Promise<{ parts: Part[]; rate: number }> {
  return bench.page.evaluate(() => ({
    rate: window.rate,
    parts: window.output.map(({ at, samples }) => ({ at, samples: Array.from(samples) })),
  }))
}

describe('the sound that comes out', () => {
  it('test_probe_MX_11_three_tracks_and_two_fades', async () => {
    bench = await Bench.open({ webgl: false, tap: true, silent: true })
    const levels = [-20, -28, -12]
    const next = levels.map((level, i) => {
      const body = noise({ seconds: 20, db: level, seed: 7 + i * 1000, before: 2, after: 3 })
      // noise of one colour: 3 dB over its RMS stands for its loudness in each of the three
      return bench.entry(`track-${i}`, { body }, { from: 2, to: 22, loudness: level + 3 })
    })
    await bench.start()
    await bench.tell(next)
    const last = next[2]?.play as string
    await bench.until({ type: 'finished', play: last }, 70)
    await bench.pause(1500)
    expect(await bench.story()).toEqual([
      ...next.map(({ play }) => `started ${play}`),
      `finished ${last}`,
    ])
    const at = (await bench.events()).filter(({ type }) => type === 'started').map((e) => e.at)
    const over = (await bench.events()).at(-1)?.at ?? 0
    expect(over - (at[2] as number)).toBeLessThan(21.5) // not by the end of the file
    for (const i of [1, 2]) {
      expect((at[i] as number) - (at[i - 1] as number)).toBeGreaterThan(11.5) // 20 s less the fade
      expect((at[i] as number) - (at[i - 1] as number)).toBeLessThan(13)
    }

    const { parts, rate } = await heard()
    if (process.env.SCREEN_KEEP) {
      const from = parts[0]?.at ?? 0
      const last = parts.at(-1) as Part
      const samples = new Float32Array(last.at + last.samples.length - from)
      for (const part of parts) samples.set(part.samples, part.at - from)
      writeFileSync(`${process.env.SCREEN_KEEP}/sound.wav`, wav(samples, rate))
    }
    const tenths = tenthsOf(parts, rate)
    const missed = tenths.filter((energy) => energy === null).length
    console.log(`${missed} of ${tenths.length} tenths were not handed over`)
    const sounds = (energy: number | null): boolean => energy !== null && db(energy) > -40
    const first = tenths.findIndex(sounds)
    const end = tenths.reduce<number>((last, energy, i) => (sounds(energy) ? i : last), 0)
    const whole = tenths.slice(first + 1, end)
    expect(whole.length / 10).toBeGreaterThan(42)
    expect(whole.length / 10).toBeLessThan(46)
    // every track at -17 dB, no hole, and no more than 3 dB less in the two fades
    expect(faults(whole, -17)).toEqual([])
    // the silence round the sound is not played; after the last track nothing is
    const after = tenths.slice(end + 3).filter((energy) => energy !== null)
    expect(after.length).toBeGreaterThan(3)
    expect(after.every((energy) => db(energy) < -90)).toBe(true)
  })

  it('tells a hole in the sound from a gap in the recording', () => {
    const rate = 1000
    const steady = (from: number, seconds: number, value = 1): Part => ({
      at: from * rate,
      samples: new Array<number>(seconds * rate).fill(value),
    })
    const judged = (...parts: Part[]) => faults(tenthsOf(parts, rate), 0)
    expect(judged(steady(0, 20))).toEqual([])
    // silence that was played, of two tenths: a hole
    const hole = judged(steady(0, 10), steady(10, 0.2, 0), steady(10.2, 9.8))
    expect(hole).toContain('a hole at 10 s')
    // the same two tenths, not handed over: nothing is said of them
    expect(judged(steady(0, 10), steady(10.2, 9.8))).toEqual([])
    // a hole beside a gap is a hole all the same
    const both = judged(steady(0, 10), steady(10.2, 0.1, 0), steady(10.3, 9.7))
    expect(both).toContain('a hole at 10.2 s')
    // too much was not handed over to say that it is well
    expect(judged(steady(0, 10), steady(10.6, 9.4))).toContain('nothing known at 10.4 s')
    const torn = Array.from({ length: 20 }, (_, i) => steady(i, 0.8))
    expect(judged(...torn).join()).toMatch(/^only \d+ of/)
    // and a dip of a whole second, with no tenth of silence in it
    expect(judged(steady(0, 10), steady(10, 1, 0.65), steady(11, 9)).join()).toContain('-3.')
  })

  it('test_probe_MX_11_the_network_is_gone_and_back', async () => {
    bench = await Bench.open({ webgl: false })
    const made = (name: string, seed: number) =>
      bench.entry(name, { body: noise({ seconds: 12, db: -20, seed }) })
    const [a, b, c, d] = ['a', 'b', 'c', 'd'].map(made)
    if (!a || !b || !c || !d) throw new Error('four tracks')
    await bench.tell([a, b, c])
    await bench.held(3) // before the start, too
    expect(bench.asked).toEqual(['a', 'b', 'c'])

    bench.down = true
    await bench.page.context().setOffline(true)
    await bench.start()
    await bench.until({ type: 'started', play: a.play })
    await bench.tell([b, c, d])
    await bench.until({ type: 'finished', play: c.play })
    expect(await bench.text('status')).toBe('Нет связи. Пробуем снова…')
    expect(await bench.story()).toEqual([
      `started ${a.play}`,
      `failed ${d.play} network`,
      `started ${b.play}`,
      `started ${c.play}`,
      `finished ${c.play}`,
    ])
    await bench.held(0) // what has sounded is let go

    bench.down = false
    await bench.page.context().setOffline(false)
    await bench.until({ type: 'started', play: d.play }, 1.5) // at once, not at the next turn
    expect(await bench.text('status')).toBe('')
    const seconds = (await bench.events()).flatMap((e) => (e.type === 'position' ? [e] : []))
    expect(seconds.length).toBeGreaterThan(3)
    expect(new Set(seconds.map((e) => e.play))).toEqual(new Set([a.play, b.play, c.play]))
  })
})
