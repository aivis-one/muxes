// Two tracks with their grids on the bench, and what came out of the loudspeakers.

import { writeFileSync } from 'node:fs'
import { expect } from 'vitest'
import type { Entry } from '../src/screen/form'
import type { Bench } from './bench'
import { gridOf, joined, song, type Song } from './beats'
import { db, tenthsOf, type Part } from './loudness'
import { wav } from './tones'

export const made = (bench: Bench, name: string, what: Song, more: Partial<Entry> = {}): Entry =>
  bench.entry(name, { body: song(what) }, { to: what.seconds ?? 120, grid: gridOf(what), ...more })

// The first track goes on from its second `at`, as after a reload: nobody waits for a minute.
export async function begin(bench: Bench, first: Entry, at: number, next: Entry[]): Promise<void> {
  await bench.tell(next, { playing: { ...first, second: at } })
  await bench.held(1 + next.length)
  await bench.start()
  await bench.until({ type: 'started', play: first.play }, 20)
}

export interface Heard {
  sound: Float32Array
  rate: number
  parts: Part[]
}

export async function heard(bench: Bench, name: string): Promise<Heard> {
  const { parts, rate } = await bench.page.evaluate(() => ({
    rate: window.rate,
    parts: window.output.map(({ at, samples }) => ({ at, samples: Array.from(samples) })),
  }))
  const sound = joined(parts)
  const keep = process.env.SCREEN_KEEP
  if (keep) writeFileSync(`${keep}/${name}.wav`, wav(sound, rate))
  // no more than the loudspeakers can, ever
  expect(sound.reduce((most, x) => Math.max(most, Math.abs(x)), 0)).toBeLessThanOrEqual(1)
  return { sound, rate, parts }
}

// The donor's two tracks were up to 31 ms apart in the same measure: no worse than that.
export const FURTHEST_MS = 30
// dB: the plain fade takes the bass from both in its middle, and here there is little else
export const PLAIN_DIP = 13

// No second is a hole or a burst; one with a single beat of a slow track is quieter by itself.
export function even(parts: Part[], rate: number, from: number, to: number, dip = 6): void {
  const seconds: number[] = []
  const tenths = tenthsOf(parts, rate)
  for (let i = from * 10; i + 10 <= to * 10; i += 10) {
    const part = tenths.slice(i, i + 10).filter((energy) => energy !== null)
    if (part.length > 5) seconds.push(db(part.reduce((a, b) => a + b, 0) / part.length))
  }
  const usual = [...seconds].sort((a, b) => a - b)[seconds.length >> 1] as number
  expect(Math.min(...seconds)).toBeGreaterThan(usual - dip)
  expect(Math.max(...seconds)).toBeLessThan(usual + 3)
}

export const startedAt = async (bench: Bench, play: string): Promise<number> =>
  (await bench.events()).find((e) => e.type === 'started' && e.play === play)?.at ?? NaN
