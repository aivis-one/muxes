export interface Analysis {
  cueIn: number
  cueOut: number
  loudnessLufs: number
  mixPoint: number
  mixable: number
}

export const PLAY_SECONDS: number
export const FADE_SECONDS: number
export function cleanName(name: string): string
export function analysisFor(sound: { from: number; to: number; loudness: number }): Analysis
