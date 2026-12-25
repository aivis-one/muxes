import { afterEach, describe, expect, it } from 'vitest'
import { Bench } from './bench'
import { apart, tempoOf, ticksOf } from './beats'
import { FURTHEST_MS, PLAIN_DIP, begin, even, heard, made, startedAt } from './pair'

let bench: Bench
afterEach(() => bench?.close())

describe('the mix on the beat, by the sound that comes out', () => {
  it.each([
    [120, 124],
    [128, 64],
  ])('test_probe_MX_23_beats_meet: %d into %d', async (one, other) => {
    bench = await Bench.open({ webgl: false, tap: true, silent: true })
    const a = made(bench, 'a', { bpm: one, tick: 'low' })
    const b = made(bench, 'b', { bpm: other, tick: 'high' })
    await begin(bench, a, 66, [b])
    await bench.until({ type: 'started', play: b.play }, 40)
    await bench.pause(34_000)
    expect(await bench.story()).toEqual([`started ${a.play}`, `started ${b.play}`])
    const { sound, rate, parts } = await heard(bench, `beats-${one}-${other}`)
    const [low, high] = [ticksOf(sound, rate, 'low'), ticksOf(sound, rate, 'high')]
    const found = apart(low, high)
    const before = tempoOf(low.slice(0, 12))
    const after = tempoOf(high.slice(-8))
    console.log(
      `${one} into ${other}: ${found.count} beats, ${found.mean.toFixed(1)} ms in the mean, ` +
        `${found.worst.toFixed(1)} at the most; ${before.toFixed(2)} before, ${after.toFixed(2)} after`,
    )
    expect(found.count).toBeGreaterThan(one === other * 2 ? 10 : 20)
    expect(found.worst).toBeLessThanOrEqual(FURTHEST_MS)
    // the one that goes keeps its tempo to the end, the one that comes has its own again
    expect(tempoOf(low.slice(-8))).toBeCloseTo(one, 0)
    expect(before).toBeCloseTo(one, 0)
    expect(after).toBeCloseTo(other, 0)
    even(parts, rate, 2, 40, 9)
  })

  it('test_probe_MX_23_beats_meet: 120 and 150 fade plainly', async () => {
    bench = await Bench.open({ webgl: false, tap: true, silent: true })
    const a = made(bench, 'a', { bpm: 120, tick: 'low' })
    const b = made(bench, 'b', { bpm: 150, tick: 'high' })
    await begin(bench, a, 92, [b])
    await bench.until({ type: 'started', play: b.play }, 20)
    // its hundred seconds are from 8.5, where the beat would have taken it in
    const since = (await startedAt(bench, b.play)) - (await startedAt(bench, a.play))
    expect(Math.abs(since - 16.5)).toBeLessThan(1)
    await bench.pause(12_000)
    const { sound, rate, parts } = await heard(bench, 'beats-120-150')
    const [low, high] = [ticksOf(sound, rate, 'low'), ticksOf(sound, rate, 'high')]
    expect(tempoOf(low.slice(-6))).toBeCloseTo(120, 0)
    expect(tempoOf(high.slice(0, 6))).toBeCloseTo(150, 0)
    even(parts, rate, 1, 26, PLAIN_DIP)
  })

  it('test_probe_MX_23_pitch', async () => {
    bench = await Bench.open({ webgl: false, tap: true, silent: true })
    const a = made(bench, 'a', { bpm: 120, tick: 'low', level: 0.02 })
    const b = made(bench, 'b', { bpm: 127, tick: 'high', pitch: 880 })
    await begin(bench, a, 74, [b])
    await bench.until({ type: 'started', play: b.play }, 40)
    await bench.pause(33_000)
    const { sound, rate } = await heard(bench, 'pitch')
    const at = (await startedAt(bench, b.play)) - (await startedAt(bench, a.play))
    const pitch = (from: number): number => pitchOf(sound, rate, from, 3)
    const [stretched, own] = [pitch(at + 12), pitch(at + 30)]
    console.log(`880 Hz: ${stretched.toFixed(1)} in the overlap, ${own.toFixed(1)} after`)
    expect(stretched).toBeGreaterThan(876)
    expect(stretched).toBeLessThan(884)
    expect(own).toBeCloseTo(880, 0)
  })

  it('test_probe_MX_23_the_fly_speaks_over_it', async () => {
    bench = await Bench.open({ webgl: false, tap: true })
    // ticks above whatever the voice has
    const a = made(bench, 'a', { bpm: 120, tick: 'higher' })
    const b = made(bench, 'b', { bpm: 124, tick: 'highest' })
    await begin(bench, a, 62, [b])
    await bench.page.evaluate(() => {
      const bubble = document.querySelector('.screen-bubble') as HTMLElement
      const said: number[] = []
      Object.assign(window, { said })
      new MutationObserver(() => {
        if (!bubble.hidden) said.push(performance.now() / 1000)
      }).observe(bubble, { attributeFilter: ['hidden'] })
    })
    await bench.until({ type: 'started', play: b.play }, 40)
    await bench.pause(33_000)
    const at = await startedAt(bench, b.play)
    const said = await bench.page.evaluate(() => (window as unknown as { said: number[] }).said)
    expect(said.some((moment) => moment >= at - 1 && moment < at + 10)).toBe(true)
    const { sound, rate } = await heard(bench, 'fly')
    const [low, high] = [ticksOf(sound, rate, 'higher'), ticksOf(sound, rate, 'highest')]
    const found = apart(low, high)
    console.log(`under the voice: ${found.count} beats, ${found.worst.toFixed(1)} ms at the most`)
    expect(found.count).toBeGreaterThan(20)
    expect(found.worst).toBeLessThanOrEqual(FURTHEST_MS)
    expect(tempoOf(high.slice(-8))).toBeCloseTo(124, 0)
  })
})

function pitchOf(sound: Float32Array, rate: number, from: number, seconds: number): number {
  const part = sound.subarray(Math.round(from * rate), Math.round((from + seconds) * rate))
  let [best, most] = [0, 0]
  for (let pitch = 820; pitch <= 940; pitch += 0.5) {
    let [cosine, sine] = [0, 0]
    part.forEach((value, i) => {
      const turn = (2 * Math.PI * pitch * i) / rate
      const window = 1 - Math.cos((2 * Math.PI * i) / part.length)
      cosine += value * window * Math.cos(turn)
      sine += value * window * Math.sin(turn)
    })
    const power = Math.hypot(cosine, sine)
    if (power > most) [best, most] = [pitch, power]
  }
  return best
}
