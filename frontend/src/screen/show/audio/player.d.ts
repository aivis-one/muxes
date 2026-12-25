import type { Analysis } from './logic.js'
import type { WayOut } from './out.js'

export interface PlayerTrack {
  id: string
  url: string
  analysis: Analysis
}

export interface PlayerHooks<T extends PlayerTrack> {
  getNextTrack(): T | null
  onStarted(track: T): void
  onFailed(track: T): void
  onFinished(track: T): void
  onProgress(): void
}

export class AutoDjPlayer<T extends PlayerTrack> {
  constructor(hooks: PlayerHooks<T>)
  readonly currentTrack: T | null
  readonly incoming: T | null
  readonly analyser: AnalyserNode | null
  readonly sounding: { id: string; position: number; from: number } | null
  readonly position: number
  readonly leavesAt: number
  readonly context: AudioContext | null
  readonly resting: boolean
  ensureAudio(): Promise<void>
  fadeMusic(value: number): void
  rest(on: boolean): void
  readonly way: WayOut | null
  start(track: T, startAt: number): Promise<void>
  leave(id: string): void
  step(): void
  close(): void
}
