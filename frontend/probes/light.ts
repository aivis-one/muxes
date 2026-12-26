// How often the picture brightens, by the picture itself.
//
// The clock is stepped, thirty frames a second, and what is heard is set for each frame. Of
// every frame the relative luminance (WCAG) is taken by a grid of nine by nine; a rise is a
// climb by RISE from the lowest since the last fall, in any window of a third of the picture
// by a third -- the area of ten degrees of sight that WCAG 2.3.1 speaks of. WCAG calls 0.10 a
// flash; five times less is counted here.
//
// What moves brightens the picture too: the wings of the MC beat 7.3 times a second, and by the
// booth they alone are up to 0.027, with her words up to 0.033 (measured, MX-26).

import type { Bench } from './bench'

export const RISE = 0.02
export const MOVING = 0.05 // more than the wings give, and half of a flash by WCAG
const FLASH = 0.1
export const MOST = 3
const FPS = 30
const WARM_S = 0.5

// What is heard, at a second of the film.
export type Heard = (seconds: number) => { bass: number; rest: number }

// Sharp kicks, six a second, then the whole of the sound on and off, 4.5 a second.
const usual =
  (half: number): Heard =>
  (seconds) => {
    const kicks = seconds < WARM_S + half
    const on = (seconds * (kicks ? 6 : 4.5)) % 1 < 0.35
    return on ? { bass: 230, rest: 230 } : { bass: 20, rest: kicks ? 40 : 10 }
  }
// On and off with every beat of a grid.
export const inStep =
  (rate: number): Heard =>
  (seconds) =>
    (seconds * rate) % 1 < 0.35 ? { bass: 230, rest: 230 } : { bass: 20, rest: 10 }
// With no beat in it: the light has only the grid to go by.
export const steady: Heard = () => ({ bass: 150, rest: 90 })

// `after`: how many times this page was looked at before: its clock goes on.
// `track`: the clock of the track goes with the frames, for a light that has its grid.
export async function brightness(
  bench: Bench,
  seconds: number,
  after = 0,
  track = false,
  heard = usual(seconds / 2),
): Promise<number[][]> {
  const zero = 1_000_000 * (after + 1)
  const count = Math.round((WARM_S + seconds) * FPS)
  const sound = Array.from({ length: count }, (_, i) => heard(i / FPS))
  const frames: number[][] = []
  for (let from = 0; from < count; from += 15) {
    const part = sound.slice(from, from + 15)
    frames.push(
      ...(await bench.page.evaluate(
        ({ part, from, fps, zero, track }) => {
          let place = 0
          if (track) {
            const currentTime = { configurable: true, get: () => place, set() {} }
            Object.defineProperty(HTMLMediaElement.prototype, 'currentTime', currentTime)
          }
          const canvas = document.querySelector('.screen > canvas') as HTMLCanvasElement
          const gl = canvas.getContext('webgl2') as WebGL2RenderingContext
          const [w, h] = [gl.drawingBufferWidth, gl.drawingBufferHeight]
          const pixels = new Uint8Array(w * h * 4)
          const linear = Array.from({ length: 256 }, (_, i) => {
            const c = i / 255
            return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4
          })
          return part.map(({ bass, rest }, i) => {
            window.heard.fill(rest)
            window.heard.fill(bass, 0, 8)
            place = (from + i) / fps
            window.draw(zero + ((from + i) * 1000) / fps)
            gl.readPixels(0, 0, w, h, gl.RGBA, gl.UNSIGNED_BYTE, pixels)
            const sums = new Array<number>(81).fill(0)
            const counts = new Array<number>(81).fill(0)
            for (let y = 0; y < h; y += 2) {
              for (let x = 0; x < w; x += 2) {
                const at = (y * w + x) * 4
                const cell = Math.floor((y * 9) / h) * 9 + Math.floor((x * 9) / w)
                const [r, g, b] = [0, 1, 2].map((k) => linear[pixels[at + k]!]!)
                sums[cell]! += 0.2126 * r! + 0.7152 * g! + 0.0722 * b!
                counts[cell]!++
              }
            }
            return sums.map((sum, cell) => sum / counts[cell]!)
          })
        },
        { part, from, fps: FPS, zero, track },
      )),
    )
  }
  return frames.slice(WARM_S * FPS)
}

export interface Rise {
  at: number // seconds from the first frame
  by: number // how far it climbed
  place: string // the window: its row and column
}

// The rises of the worst second, in the worst of the windows.
export function worst(frames: number[][], { fps = FPS, rise = RISE } = {}): Rise[] {
  let most: Rise[] = []
  for (let top = 0; top <= 6; top++) {
    for (let left = 0; left <= 6; left++) {
      const found: { at: number; by: number }[] = []
      let low = Infinity
      let high = -Infinity
      let climbing = false
      frames.forEach((cells, i) => {
        let light = 0
        for (let y = top; y < top + 3; y++)
          for (let x = left; x < left + 3; x++) light += cells[y * 9 + x]!
        light /= 9
        if (climbing) {
          high = Math.max(high, light)
          ;(found.at(-1) as { by: number }).by = high - low
          if (high - light >= rise) [climbing, low] = [false, light]
        } else {
          low = Math.min(low, light)
          if (light - low >= rise) {
            found.push({ at: i, by: light - low })
            ;[climbing, high] = [true, light]
          }
        }
      })
      for (const { at: from } of found) {
        const second = found.filter(({ at }) => at >= from && at < from + fps)
        if (second.length > most.length) {
          most = second.map(({ at, by }) => ({ at: at / fps, by, place: `${top}, ${left}` }))
        }
      }
    }
  }
  return most
}

// The frames in which the whole picture brightens at once, by a fifth of what is counted above.
export function jumps(frames: number[][]): number[] {
  const lights = frames.map((cells) => cells.reduce((a, b) => a + b) / cells.length)
  const found: number[] = []
  lights.forEach((light, i) => {
    const last = found.at(-1) ?? -Infinity
    if (i > 0 && light - lights[i - 1]! > RISE / 5 && i - last > 3) found.push(i)
  })
  return found
}

export const rises = (frames: number[][], fps = FPS, rise = RISE): number =>
  worst(frames, { fps, rise }).length

// For the log: how many by a fifth of a flash, by half of one, and by a whole one.
export const byThree = (frames: number[][], fps = FPS): string =>
  [RISE, MOVING, FLASH].map((rise) => `${rises(frames, fps, rise)} by ${rise}`).join(', ')

// For a probe that fails: each rise of the worst second, and how strong it is.
export function strengths(frames: number[][], fps = FPS, rise = RISE): string {
  const found = worst(frames, { fps, rise })
  const each = found.map(({ at, by }) => `${by.toFixed(3)} at ${at.toFixed(2)} s`)
  return `${byThree(frames, fps)}; window ${found[0]?.place}: ${each.join(', ')}`
}
