// How often the picture brightens, by the picture itself.
//
// The clock is stepped, thirty frames a second, and what is heard is set for each frame. Of
// every frame the relative luminance (WCAG) is taken by a grid of nine by nine; a rise is a
// climb by RISE from the lowest since the last fall, in any window of a third of the picture
// by a third -- the area of ten degrees of sight that WCAG 2.3.1 speaks of. WCAG calls 0.10 a
// flash; five times less is counted here.

import type { Bench } from './bench'

export const RISE = 0.02
export const MOST = 3
const FPS = 30
const WARM_S = 0.5

// Sharp kicks, six a second, then the whole of the sound on and off, 4.5 a second.
const heardAt = (seconds: number, half: number): { bass: number; rest: number } => {
  const kicks = seconds < WARM_S + half
  const on = (seconds * (kicks ? 6 : 4.5)) % 1 < 0.35
  return on ? { bass: 230, rest: 230 } : { bass: 20, rest: kicks ? 40 : 10 }
}

// `after`: how many times this page was looked at before: its clock goes on.
// `track`: the clock of the track goes with the frames, for a light that has its grid.
export async function brightness(
  bench: Bench,
  seconds: number,
  after = 0,
  track = false,
): Promise<number[][]> {
  const zero = 1_000_000 * (after + 1)
  const count = Math.round((WARM_S + seconds) * FPS)
  const sound = Array.from({ length: count }, (_, i) => heardAt(i / FPS, seconds / 2))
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

// The most rises that any second has, in the worst of the windows.
export function rises(frames: number[][], fps = FPS): number {
  let most = 0
  for (let top = 0; top <= 6; top++) {
    for (let left = 0; left <= 6; left++) {
      const at: number[] = []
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
          if (high - light >= RISE) [climbing, low] = [false, light]
        } else {
          low = Math.min(low, light)
          if (light - low >= RISE) {
            at.push(i)
            ;[climbing, high] = [true, light]
          }
        }
      })
      for (const from of at)
        most = Math.max(most, at.filter((i) => i >= from && i < from + fps).length)
    }
  }
  return most
}
