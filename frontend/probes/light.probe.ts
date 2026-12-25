import { mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { build } from 'vite'
import { afterAll, beforeAll, describe, expect, it } from 'vitest'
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
// Every look with the light of the evening, every light once more; CI takes them by halves, on
// two machines. SCREEN_LIGHT=all takes all twelve, and longer.
const HALVES = {
  first: ['new-year show', 'neon show', 'neon colours'],
  second: ['golden show', 'plain show', 'plain off'],
}
const PART = process.env.SCREEN_LIGHT || 'both'
if (!['first', 'second', 'both', 'all'].includes(PART)) throw new Error(`SCREEN_LIGHT=${PART}`)
const asked = [
  ...(PART === 'second' ? [] : HALVES.first),
  ...(PART === 'first' ? [] : HALVES.second),
]
const PAIRS = PART === 'all' ? all : all.filter((pair) => asked.includes(pair.join(' ')))
const SECONDS = PART === 'all' ? 8 : 2

let bench: Bench

// A page takes long to come, so one is for all the pairs: the look is changed on it.
async function open(dist?: string): Promise<void> {
  bench = await Bench.open({
    dist,
    frames: true,
    spectrum: true,
    size: { width: 320, height: 180 },
  })
  const track = bench.entry('any', { body: noise({ seconds: 5, db: -20, seed: 3 }) })
  await bench.start()
  await bench.tell([track])
  await bench.until({ type: 'started', play: track.play })
  await bench.pause(200) // the picture is given the sound
}

async function seen(flies: string, light: string, after = 0): Promise<number[][]> {
  await bench.tell([], { look: { flies, scene: LOOKS[flies] as string, light } })
  return brightness(bench, SECONDS, after)
}

describe('test_probe_MX_11_no_more_than_three_flashes', () => {
  beforeAll(() => open())
  afterAll(() => bench?.close())

  it.each(PAIRS.map((pair, i) => [...pair, i] as const))('%s, %s', async (flies, light, i) => {
    const frames = await seen(flies, light, i)
    const most = rises(frames)
    const lights = frames.map((cells) => cells.reduce((a, b) => a + b) / cells.length)
    const [low, high] = [Math.min(...lights), Math.max(...lights)]
    console.log(`${flies}, ${light}: ${most} rises, light ${low.toFixed(3)} to ${high.toFixed(3)}`)
    expect(low).toBeGreaterThan(0.001) // a picture there is
    expect(most).toBeLessThanOrEqual(MOST)
  })
})

describe.skipIf(PART === 'first')('the count of the flashes', () => {
  afterAll(() => bench?.close())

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
    await open(dist)
    const most = rises(await seen('plain', 'show'))
    rmSync(dist, { recursive: true })
    expect(most).toBeGreaterThan(MOST)
  })
})
