// The fly at midnight, on the built screen: before the scene, in it, after it, and in a
// rehearsal; and how loud all of it is together.

import { readFileSync, writeFileSync } from 'node:fs'
import { afterEach, describe, expect, it } from 'vitest'
import { readPhrases } from '../src/screen/mc/phrases'
import { Bench, type Options } from './bench'
import { noise, tone, wav } from './tones'

let bench: Bench
afterEach(() => bench?.close())

const VIRTUAL: Options = { webgl: false, seed: 5 }
const { all } = readPhrases(readFileSync('src/screen/mc/phrases.txt', 'utf-8'))

function sectionOf(text: string): string {
  const shape = (line: string): string =>
    line.replace(/[.*+?^$()|[\]\\]/g, '\\$&').replace(/\{\w+\}/g, '.+')
  return all.find(({ line }) => new RegExp(`^${shape(line)}$`, 'u').test(text))?.section ?? text
}

// The bubbles of so many seconds of the page's time, looked at twice in each: when, by the
// seconds from `zero`, and of which section.
async function bubbles(from: number, to: number): Promise<{ at: number; section: string }[]> {
  const seen: { at: number; section: string }[] = []
  let last = ''
  for (let at = from; at < to; at += 0.5) {
    await bench.pass(0.5)
    const text = (await bench.text('words')) ?? ''
    if (text !== '' && text !== last) seen.push({ at: at + 0.5, section: sectionOf(text) })
    last = text
  }
  return seen
}

// A track that sounds, and its first bubble is up.
async function playing(more: object): Promise<void> {
  bench = await Bench.open(VIRTUAL)
  const track = bench.entry('a', { body: tone(440, 300, -20) }, { to: 300 })
  await bench.page.evaluate(() => (document.querySelector('.screen-start') as HTMLElement).click())
  await bench.tell([track], more)
  await expect
    .poll(() => bench.pass(0.2).then(() => bench.text('words')), { timeout: 20_000 })
    .toContain('name of a')
}

const sections = (seen: { section: string }[]): string[] => [
  ...new Set(seen.map(({ section }) => section)),
]

describe('the fly at midnight', () => {
  it('test_probe_MX_14_silent_at_midnight', async () => {
    bench = await Bench.open(VIRTUAL)
    const midnight = await bench.midnight(1_290) // 23:38:30
    await bench.close()
    await playing({ midnight })
    const zero = -(midnight.at - (await bench.now())) / 1000
    const early = await bubbles(zero, -1_201)
    expect(sections(early)).toEqual(['track', 'between'])
    const near = await bubbles(-1_201, -15)
    expect(near.length).toBeGreaterThan(24)
    expect(sections(near.filter(({ at }) => at > -1_199))).toEqual(['near'])
    // one second for the bubble that is up to go
    await bench.pass(1)
    expect(await bench.page.isVisible('.screen-bubble')).toBe(false)
    expect(await bubbles(-14, 1)).toEqual([])
    expect(await bench.page.locator('.mn').count()).toBe(1)
    expect(await bubbles(1, 74.5)).toEqual([])
    const after = await bubbles(74.5, 300)
    expect(after[0]?.at).toBeLessThan(78) // the word is hers as soon as the scene is over
    expect(after.length).toBeGreaterThan(4)
    expect(sections(after)).toEqual(['after'])
    expect(bench.own()).not.toMatch(/uncaught|left out|passed by/)
  })

  it('test_probe_MX_14_silent_in_a_rehearsal', async () => {
    await playing({})
    await bench.rehearse('one') // under the bubble
    await bench.pass(0.5)
    expect(await bench.page.isVisible('.screen-bubble')).toBe(false)
    expect(await bubbles(-14.5, 74.5)).toEqual([])
    const after = await bubbles(74.5, 160)
    expect(after.length).toBeGreaterThanOrEqual(2)
    expect(sections(after)).toEqual(['between']) // it was no midnight
  })

  // The bell and the fireworks go past the limiter of the music, as the voice does.
  it('test_probe_MX_14_midnight_under_one_ceiling', async () => {
    bench = await Bench.open({ webgl: false, tap: true })
    const body = noise({ seconds: 120, db: -14, seed: 7 })
    const track = bench.entry('loud', { body }, { to: 120, loudness: -20 })
    await bench.start()
    await bench.tell([track])
    await bench.until({ type: 'started', play: track.play })
    await bench.pause(1_000)
    await bench.rehearse('one')
    await bench.pause(97_000)
    const { parts, rate } = await bench.page.evaluate(() => ({
      rate: window.rate,
      parts: window.output.map(({ at, samples }) => ({ at, samples: Array.from(samples) })),
    }))
    const from = parts[0]?.at ?? 0
    const last = parts.at(-1) as (typeof parts)[number]
    const samples = new Float32Array(last.at + last.samples.length - from)
    for (const part of parts) samples.set(part.samples, part.at - from)
    if (process.env.SCREEN_KEEP) {
      writeFileSync(`${process.env.SCREEN_KEEP}/mc-midnight.wav`, wav(samples, rate))
    }
    const peak = (a: number, b: number): number => {
      const some = samples.subarray((a + 16) * rate, (b + 16) * rate)
      return some.reduce((most, x) => Math.max(most, Math.abs(x)), 0)
    }
    const found = {
      music: peak(-15.5, -13),
      bell: peak(-1, 6),
      fireworks: peak(6, 24),
      'fireworks over the music': peak(30, 62),
      'the fly after it': peak(75, 81),
    }
    const pressed = samples.reduce((count, x) => count + Number(Math.abs(x) > 0.97), 0)
    console.log(JSON.stringify(found), `pressed: ${pressed} of ${samples.length}`)
    expect(Math.min(found.bell, found.fireworks)).toBeGreaterThan(0.1)
    expect(found['fireworks over the music']).toBeGreaterThan(0.97) // it did have work
    for (const each of Object.values(found)) expect(each).toBeLessThanOrEqual(1)
  })
})
