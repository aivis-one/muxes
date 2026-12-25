export interface Pulse {
  (dt: number, beat: number): number
  since(): number
  take(): void
  ready(): boolean
}

export function createPulse(): Pulse
