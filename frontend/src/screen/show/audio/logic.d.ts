import type { Grid } from '../../form'

export interface Analysis {
  cueIn: number
  cueOut: number
  loudnessLufs: number
  grid: Grid | null
  mixPoint: number
  mixable: number
}

export interface Plan {
  exitAt: number // where the outgoing track is, and the incoming one, as the overlap begins
  entryAt: number
  length: number // of the overlap, seconds
  preroll: number
  rate: number // of the incoming track
}

export const PLAY_SECONDS: number
export const FADE_SECONDS: number
export const MATCH_TOLERANCE: number
export function cleanName(name: string): string
export function analysisFor(sound: {
  from: number
  to: number
  loudness: number
  grid?: Grid | null
}): Analysis
export function startingAt(analysis: Analysis, from: number): Analysis
export function entryOf(analysis: Analysis): number | undefined
export function beatPlan(from: Analysis, to: Analysis, position: number): Plan | null
export function phaseError(plan: Plan, fromPosition: number, toPosition: number): number
export function correctedRate(plan: Plan, error: number, most: number): number
