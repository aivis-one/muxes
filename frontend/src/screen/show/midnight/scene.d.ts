export interface Music {
  level(value: number): void
  rest(on: boolean): void
}

export interface Parts {
  view: {
    soon(seconds: number | null): void
    update(t: number, year: number): void
    remove(): void
  }
  sky: { launch(rockets: number): void; stop(): void }
  sound: { tick(digit: number): void; midnight(): void; clink(): void; stop(): void }
  music: Music
  cheer: { step(t: number): void; stop(): void }
  log(error: unknown): void
}

export interface Scene {
  readonly running: boolean
  readonly real: boolean
  readonly second: number | null
  step(t: number | null, year: number, trial: number | null): void
  rehearse(year: number): boolean
  close(): void
}

export function createScene(parts: Parts): Scene
