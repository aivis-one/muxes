import type { Look } from '../../form'

export interface Stage {
  readonly canvas: HTMLCanvasElement
  readonly flies: readonly unknown[]
  mayBrighten(): boolean
  apart(seconds?: number): void
  wear(look: Look): void
  hear(analyser: AnalyserNode): void
  talk(on: boolean): void
  close(): void
}

export function createStage(sign: string): Stage
