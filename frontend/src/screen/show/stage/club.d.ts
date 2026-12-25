export interface Pulse {
  (dt: number, beat: number): number
  since(): number
  take(): void
  ready(): boolean
  apart(seconds?: number): void
}

export function createPulse(): Pulse
export function createTurn(now?: () => number): () => boolean
