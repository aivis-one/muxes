// The whole picture of midnight, as the browser puts it together: the stage, the fireworks
// and the digits over it. The time, the animations and chance are in the hands of the probe;
// each frame is a picture that Chrome takes of the page.

import { inflateSync } from 'node:zlib'
import type { CDPSession } from 'playwright-core'
import type { Bench } from './bench'

export const SIZE = { width: 1280, height: 720 } // the fireworks are drawn in its pixels
export const SCALE = 0.25
const STEP = 1 / 60

const LINEAR = Array.from({ length: 256 }, (_, i) => {
  const c = i / 255
  return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4
})

export interface Frame {
  t: number // seconds from midnight
  cells: number[] // the light of nine by nine
}

export interface Film {
  from: number // seconds from midnight
  to: number
  fps: number
  stage: boolean // the club with it; without -- a bench with no WebGL
  keep?: (t: number, png: Buffer) => void
}

// The page is at `at` seconds from midnight; the film takes it to its end.
export async function film(bench: Bench, at: number, { from, to, fps, stage, keep }: Film) {
  const session = await bench.page.context().newCDPSession(bench.page)
  const frames: Frame[] = []
  const every = Math.round(60 / fps)
  const first = Math.round((from - at) * 60)
  const last = Math.round((to - at) * 60)
  for (let done = 0; done < last;) {
    // up to the first frame by half seconds, then frame by frame
    const count = done < first ? Math.min(30, first - done) : every
    const taken = done >= first
    done += count
    const t = at + done * STEP
    await bench.page.evaluate(
      ({ t, count, drawn, step }) => {
        for (let k = count - 1; k >= 0; k--) {
          // sharp kicks, six a second, as long as the music sounds: it rests from -10 to 25
          const second = t - k * step
          const sounds = second < -10 || second >= 25
          const on = (((second * 6) % 1) + 1) % 1 < 0.35
          window.heard.fill(sounds ? (on ? 230 : 40) : 0)
          window.heard.fill(sounds ? (on ? 230 : 20) : 0, 0, 8)
          window.pass(step * 1000, drawn && k === 0)
        }
        window.still()
      },
      { t, count, drawn: taken && stage, step: STEP },
    )
    if (!taken) continue
    const png = await picture(session)
    keep?.(t, png)
    frames.push({ t, cells: light(png) })
  }
  await session.detach()
  return frames
}

async function picture(session: CDPSession): Promise<Buffer> {
  const { data } = await session.send('Page.captureScreenshot', {
    format: 'png',
    optimizeForSpeed: true,
    clip: { x: 0, y: 0, ...SIZE, scale: SCALE },
  })
  return Buffer.from(data, 'base64')
}

function light(png: Buffer): number[] {
  const { width, height, depth, pixels } = decode(png)
  const sums = new Array<number>(81).fill(0)
  const counts = new Array<number>(81).fill(0)
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      const at = (y * width + x) * depth
      const cell = Math.floor((y * 9) / height) * 9 + Math.floor((x * 9) / width)
      const [r, g, b] = [0, 1, 2].map((k) => LINEAR[pixels[at + k]!]!)
      sums[cell]! += 0.2126 * r! + 0.7152 * g! + 0.0722 * b!
      counts[cell]!++
    }
  }
  return sums.map((sum, i) => sum / counts[i]!)
}

// A PNG of Chrome: eight bits, colour, with alpha or without, no interlace.
function decode(png: Buffer): { width: number; height: number; depth: number; pixels: Buffer } {
  const [width, height] = [png.readUInt32BE(16), png.readUInt32BE(20)]
  const depth = png[25] === 6 ? 4 : 3
  const parts: Buffer[] = []
  for (let at = 8; at < png.length;) {
    const length = png.readUInt32BE(at)
    if (png.toString('latin1', at + 4, at + 8) === 'IDAT') {
      parts.push(png.subarray(at + 8, at + 8 + length))
    }
    at += 12 + length
  }
  const raw = inflateSync(Buffer.concat(parts))
  const line = width * depth
  const pixels = Buffer.alloc(line * height)
  for (let y = 0; y < height; y++) {
    const filter = raw[y * (line + 1)]
    for (let i = 0; i < line; i++) {
      const a = i >= depth ? pixels[y * line + i - depth]! : 0
      const b = y > 0 ? pixels[(y - 1) * line + i]! : 0
      const c = i >= depth && y > 0 ? pixels[(y - 1) * line + i - depth]! : 0
      let guess = 0
      if (filter === 1) guess = a
      else if (filter === 2) guess = b
      else if (filter === 3) guess = (a + b) >> 1
      else if (filter === 4) {
        const [pa, pb, pc] = [Math.abs(b - c), Math.abs(a - c), Math.abs(a + b - 2 * c)]
        guess = pa <= pb && pa <= pc ? a : pb <= pc ? b : c
      }
      pixels[y * line + i] = (raw[y * (line + 1) + 1 + i]! + guess) & 255
    }
  }
  return { width, height, depth, pixels }
}
