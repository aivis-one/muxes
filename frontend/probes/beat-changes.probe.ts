import { afterEach, describe, expect, it } from 'vitest'
import type { Entry } from '../src/screen/form'
import { Bench } from './bench'
import { apart, tempoOf, ticksOf } from './beats'
import { FURTHEST_MS, PLAIN_DIP, begin, even, heard, made, startedAt } from './pair'

let bench: Bench
afterEach(() => bench?.close())

describe('what changes on the way to the beat', () => {
  it('test_probe_MX_23_next_changes', async () => {
    bench = await Bench.open({ webgl: false, tap: true, silent: true })
    const a = made(bench, 'a', { bpm: 120, tick: 'low' })
    const [b, c, d] = ['b', 'c', 'd'].map((name, i) =>
      made(bench, name, { bpm: 122 + i, tick: 'high' }),
    ) as [Entry, Entry, Entry]
    await begin(bench, a, 70, [b, c, d])
    const began = await startedAt(bench, a.play)
    const at = async (second: number): Promise<void> => {
      const now = (await bench.page.evaluate(() => performance.now())) / 1000
      await bench.pause(Math.max(0, (began + second - 70 - now) * 1000))
    }
    await at(72) // b is loaded: it is taken away
    await bench.tell([c, d])
    await at(78) // c runs in: the order is another
    await bench.tell([d, c])
    // d has its own place, a phrase later; in the overlap it is left at once
    await bench.until({ type: 'started', play: d.play }, 30)
    expect((await startedAt(bench, d.play)) - began).toBeCloseTo(18.5, 0)
    await bench.pause(4000)
    await bench.tell([c])
    await bench.skip(d.play)
    await bench.until({ type: 'started', play: c.play }, 4)
    await bench.pause(12_000)
    expect(await bench.story()).toEqual([a, d, c].map(({ play }) => `started ${play}`))
    const { parts, rate, sound } = await heard(bench, 'next-changes')
    even(parts, rate, 1, 34, PLAIN_DIP)
    expect(tempoOf(ticksOf(sound, rate, 'high').slice(-6))).toBeCloseTo(123, 0)
  })

  it('test_probe_MX_23_file_replaced', async () => {
    bench = await Bench.open({ webgl: false, tap: true, silent: true })
    const a = made(bench, 'a', { bpm: 120, tick: 'low' })
    // what was there first is off by a quarter of a second against the grid that comes
    const old = made(bench, 'old', { bpm: 124, tick: 'high' }, { from: 0.25, grid: null })
    await begin(bench, a, 60, [old])
    const better = {
      ...made(bench, 'better', { bpm: 124, tick: 'high' }),
      ...{ play: old.play, track: old.track },
    }
    const { body } = bench.files.get('better') ?? {}
    bench.files.delete('better') // it does not come yet
    await bench.tell([better])
    await bench.pause(12_000)
    bench.files.set('better', { body })
    await bench.until({ type: 'started', play: old.play }, 40)
    await bench.pause(17_000)
    const { sound, rate } = await heard(bench, 'file-replaced')
    const found = apart(ticksOf(sound, rate, 'low'), ticksOf(sound, rate, 'high'))
    console.log(`the better file: ${found.worst.toFixed(1)} ms at the most`)
    expect(found.count).toBeGreaterThan(20)
    expect(found.worst).toBeLessThanOrEqual(FURTHEST_MS)
  })
})
