export interface WayOut {
  readonly context: BaseAudioContext
  readonly music: GainNode
  readonly all: AudioNode
}

export const KNEE: number
export function ceiling(x: number): number
export function createWayOut(context: BaseAudioContext): WayOut
