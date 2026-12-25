// Music made for the mix on the beat: a kick that is heard in a band of its own, so that two
// tracks are told apart when both sound, a bass and a tone. And the beats of what came out.

import { wav } from './tones'
import type { Part } from './loudness'
import type { Piece } from '../src/screen/form'

const RATE = 44_100
const FIRST = 0.5
export const TICKS = { low: 3000, high: 7000, higher: 10_500, highest: 14_000 } as const
export type Tick = keyof typeof TICKS

export interface Song {
  bpm: number
  tick: Tick
  seconds?: number
  pitch?: number // of a steady tone under it
  level?: number // of all of it, 1 as a rule
}

export function song({ bpm, tick, seconds = 120, pitch = 0, level = 1 }: Song): Buffer {
  const all = new Float32Array(seconds * RATE)
  const beat = 60 / bpm
  for (let at = FIRST; at < seconds - 0.4; at += beat) {
    const from = Math.round(at * RATE)
    for (let i = 0; i < 0.03 * RATE; i++) {
      const t = i / RATE
      all[from + i]! += 0.35 * Math.sin(2 * Math.PI * TICKS[tick] * t) * Math.exp(-t / 0.008)
    }
    for (let i = 0; i < 0.3 * RATE; i++) {
      const t = i / RATE
      all[from + i]! += 0.4 * Math.sin(2 * Math.PI * 55 * t) * Math.exp(-t / 0.1)
    }
  }
  if (pitch) {
    all.forEach((_, i) => (all[i]! += 0.1 * Math.sin((2 * Math.PI * pitch * i) / RATE)))
  }
  return wav(all.map((value) => value * level))
}

export function gridOf({ bpm, seconds = 120 }: Pick<Song, 'bpm' | 'seconds'>): Piece {
  const beat = 60 / bpm
  const borders: number[] = []
  for (let at = FIRST; at + 32 * beat < seconds; at += 16 * beat) borders.push(at)
  return {
    ...{ firstBeat: FIRST, beatInterval: beat, downbeat: FIRST, barInterval: 4 * beat },
    ...{ phraseAnchor: FIRST, phraseInterval: 16 * beat },
    ...{ inBorders: borders, outBorders: borders },
  }
}

export function joined(parts: Part[]): Float32Array {
  const from = parts[0]?.at ?? 0
  const last = parts.at(-1)
  const all = new Float32Array((last?.at ?? 0) + (last?.samples.length ?? 0) - from)
  for (const { at, samples } of parts) all.set(samples, at - from)
  return all
}

// How loud one pitch is, a millisecond at a time, by a window of four.
function loudness(sound: Float32Array, rate: number, pitch: number, step: number): Float32Array {
  const [cosine, sine] = [new Float64Array(sound.length + 1), new Float64Array(sound.length + 1)]
  for (let i = 0; i < sound.length; i++) {
    const turn = (2 * Math.PI * pitch * i) / rate
    cosine[i + 1] = cosine[i]! + sound[i]! * Math.cos(turn)
    sine[i + 1] = sine[i]! + sound[i]! * Math.sin(turn)
  }
  const half = 2 * step
  return Float32Array.from({ length: Math.floor(sound.length / step) }, (_, k) => {
    const from = Math.max(0, k * step - half)
    const to = Math.min(sound.length, k * step + half)
    return Math.hypot(cosine[to]! - cosine[from]!, sine[to]! - sine[from]!) / (to - from)
  })
}

// The moments of the ticks, seconds: where each has risen to half of its height.
export function ticksOf(sound: Float32Array, rate: number, tick: Tick): number[] {
  const step = Math.round(rate / 1000)
  const loud = loudness(sound, rate, TICKS[tick], step)
  const least = loud.reduce((a, b) => Math.max(a, b), 0) * 0.08
  const found: number[] = []
  for (let k = 0; k < loud.length; k++) {
    if (loud[k]! < least) continue
    const near = loud.subarray(k, k + 25)
    const top = near.reduce((a, b) => Math.max(a, b), 0)
    const first = Math.max(0, k - 10)
    const rise = loud.subarray(first, k + 25).findIndex((v) => v >= top / 2)
    found.push(((first + rise) * step) / rate)
    k += 150
  }
  return found
}

export interface Apart {
  count: number // of the beats that had a pair
  mean: number // ms, of the one against the other
  worst: number // ms, without a sign
}

// How far apart the beats of two tracks are while both are heard.
export function apart(one: number[], other: number[]): Apart {
  const off = other.flatMap((at) => {
    const nearest = one.reduce((a, b) => (Math.abs(b - at) < Math.abs(a - at) ? b : a), Infinity)
    return Math.abs(nearest - at) < 0.2 ? [(at - nearest) * 1000] : []
  })
  return {
    count: off.length,
    mean: off.reduce((a, b) => a + b, 0) / off.length,
    worst: Math.max(...off.map(Math.abs)),
  }
}

// By the usual gap: a tick that is lost at the foot of a fade does not count.
export const tempoOf = (ticks: number[]): number => {
  const gaps = ticks.slice(1).map((at, i) => at - ticks[i]!)
  const usual = [...gaps].sort((a, b) => a - b)[gaps.length >> 1] as number
  const near = gaps.filter((gap) => Math.abs(gap / usual - 1) < 0.1)
  return (60 * near.length) / near.reduce((a, b) => a + b, 0)
}
