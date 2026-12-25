import type { Look } from '../../form'

export interface Stage {
  readonly canvas: HTMLCanvasElement
  wear(look: Look): void
  hear(analyser: AnalyserNode): void
  close(): void
}

export function createStage(sign: string): Stage
