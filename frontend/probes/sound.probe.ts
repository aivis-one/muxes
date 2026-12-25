import { writeFileSync } from 'node:fs'
import { afterEach, describe, expect, it } from 'vitest'
import { Bench } from './bench'
import { noise, wav } from './tones'

let bench: Bench
afterEach(() => bench.close())

const db = (energy: number): number => 10 * Math.log10(Math.max(energy, 1e-12))

// The energy of the output by tenths of a second, from the first that is heard.
async function heard(): Promise<{ tenths: number[]; samples: Float32Array; rate: number }> {
  const { rate, parts } = await bench.page.evaluate(() => ({
    rate: window.rate,
    parts: window.output.map(({ at, samples }) => ({ at, samples: Array.from(samples) })),
  }))
  // by the clock of the sound: what the machine did not hand over is left out, not joined
  const start = parts[0]?.at ?? 0
  const last = parts.at(-1)
  const samples = new Float32Array((last?.at ?? 0) + (last?.samples.length ?? 0) - start)
  const size = rate / 10
  const length = Math.floor(samples.length / size)
  const sums = new Float64Array(length)
  const counts = new Float64Array(length)
  for (const { at, samples: part } of parts) {
    samples.set(part, at - start)
    part.forEach((value, i) => {
      const tenth = Math.floor((at - start + i) / size)
      if (tenth >= length) return
      sums[tenth]! += value * value
      counts[tenth]!++
    })
  }
  // of a tenth that was hardly handed over nothing is said; there are few, and none together
  const unknown = Array.from(counts, (count) => count < size / 4)
  expect(unknown.filter(Boolean).length).toBeLessThan(length / 20)
  expect(unknown.some((one, i) => one && unknown[i + 1])).toBe(false)
  const tenths = Array.from(sums, (sum, i) => sum / counts[i]!)
  unknown.forEach((one, i) => {
    if (one) tenths[i] = tenths[i - 1] ?? 0
  })
  return { tenths, samples, rate }
}

describe('the sound that comes out', () => {
  it('test_probe_MX_11_three_tracks_and_two_fades', async () => {
    bench = await Bench.open({ webgl: false, tap: true })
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

    const { tenths, samples, rate } = await heard()
    if (process.env.SCREEN_KEEP) {
      writeFileSync(`${process.env.SCREEN_KEEP}/sound.wav`, wav(samples, rate))
    }
    const first = tenths.findIndex((energy) => db(energy) > -40)
    const end = tenths.reduce((last, energy, i) => (db(energy) > -40 ? i : last), 0)
    const whole = tenths.slice(first + 1, end)
    expect(whole.length / 10).toBeGreaterThan(42)
    expect(whole.length / 10).toBeLessThan(46)
    // every track at -17 dB, and in no second of the two fades 3 dB less, or louder than it was
    expect(Math.min(...whole.map(db))).toBeGreaterThan(-17 - 6) // no hole of a tenth either
    const seconds = whole
      .slice(9)
      .map((_, i) => db(whole.slice(i, i + 10).reduce((a, b) => a + b) / 10) + 17)
    expect(Math.min(...seconds)).toBeGreaterThan(-3)
    expect(Math.max(...seconds)).toBeLessThan(2)
    // the silence round the sound is not played; after the last track nothing is
    expect(tenths.slice(end + 3).every((energy) => db(energy) < -90)).toBe(true)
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
