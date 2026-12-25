import { mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { build } from 'vite'
import { afterEach, describe, expect, it } from 'vitest'
import { Bench } from './bench'
import { MOST, brightness, rises } from './light'
import { noise } from './tones'

const LOOKS: Record<string, string> = {
  'new-year': 'winter',
  neon: 'neon-club',
  golden: 'golden-hall',
  plain: 'plain',
}
const LIGHTS = ['show', 'colours', 'off']
const all = Object.keys(LOOKS).flatMap((flies) => LIGHTS.map((light) => [flies, light] as const))
// CI has four minutes: every look with the light of the evening, every light once more.
// SCREEN_LIGHT=all takes all twelve, and longer.
const WHOLE = process.env.SCREEN_LIGHT === 'all'
const PAIRS = WHOLE
  ? all
  : all.filter(
      ([flies, light]) =>
        light === 'show' ||
        `${flies} ${light}` === 'neon colours' ||
        `${flies} ${light}` === 'golden off',
    )
const SECONDS = WHOLE ? 8 : 2.4

let bench: Bench
afterEach(() => bench.close())

async function seen(flies: string, light: string, seconds: number, dist?: string) {
  bench = await Bench.open({
    dist,
    frames: true,
    spectrum: true,
    size: { width: 320, height: 180 },
  })
  const body = noise({ seconds: 5, db: -20, seed: 3 })
  const track = bench.entry('any', { body })
  await bench.start()
  await bench.tell([track], { look: { flies, scene: LOOKS[flies] as string, light } })
  await bench.until({ type: 'started', play: track.play })
  await bench.page.waitForTimeout(200) // the picture is given the sound
  return brightness(bench, seconds)
}

describe('test_probe_MX_11_no_more_than_three_flashes', () => {
  it.each(PAIRS)('%s, %s', async (flies, light) => {
    const frames = await seen(flies, light, SECONDS)
    const most = rises(frames)
    const lights = frames.map((cells) => cells.reduce((a, b) => a + b) / cells.length)
    const [low, high] = [Math.min(...lights), Math.max(...lights)]
    console.log(`${flies}, ${light}: ${most} rises, light ${low.toFixed(3)} to ${high.toFixed(3)}`)
    expect(low).toBeGreaterThan(0.001) // a picture there is
    expect(most).toBeLessThanOrEqual(MOST)
  })

  // The hearing of a kick has a pause of its own, so one limit taken away is not seen: both go.
  it('sees it when the limits are taken away', async () => {
    const dist = mkdtempSync(join(tmpdir(), 'screen-'))
    const planted: string[] = []
    const plant = (code: string, id: string, file: string, from: string, to: string): string => {
      if (!id.endsWith(file)) return code
      expect(code.split(from)).toHaveLength(2)
      planted.push(file)
      return code.replace(from, to)
    }
    await build({
      logLevel: 'error',
      build: { outDir: dist, emptyOutDir: true },
      plugins: [
        {
          name: 'defect',
          enforce: 'pre',
          transform: (code, id) =>
            plant(
              plant(code, id, 'fly/beat.js', 'since > 0.28', 'since > 0'),
              id,
              'stage/club.js',
              'since >= 0.34) {',
              'since >= 0) {',
            ),
        },
      ],
    })
    expect(planted.sort()).toEqual(['fly/beat.js', 'stage/club.js'])
    const most = rises(await seen('plain', 'show', SECONDS, dist))
    rmSync(dist, { recursive: true })
    expect(most).toBeGreaterThan(MOST)
  })
})
