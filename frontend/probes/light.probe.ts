import { afterAll, beforeAll, describe, expect, it } from 'vitest'
import { Bench } from './bench'
import {
  MOST,
  MOVING,
  RISE,
  brightness,
  byThree,
  inStep,
  jumps,
  rises,
  steady,
  strengths,
  type Heard,
} from './light'
import { gridOf, song } from './beats'
import { planted, type Edit } from './plant'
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

// The wings of the flies stand: what is left of the changes is the light.
const STILL: Edit = ['fly/fly.js', 'const buzz = Math.sin(t * 46) * (', 'const buzz = 0 * (']
// The hearing of a kick has a pause of its own, so one limit taken away is not seen: both go.
const NO_LIMITS: Edit[] = [
  ['fly/beat.js', 'since > 0.28', 'since > 0'],
  ['stage/club.js', 'since >= gap) {', 'since >= 0) {'],
]
const BPM = 240

let bench: Bench

// A page takes long to come, so one is for all the pairs: the look is changed on it. The fly says
// nothing: what she says and when is by chance and by the clock of the machine, and her wings
// beat wider as she speaks. Without her the count is the same every time.
async function open(dist?: string): Promise<void> {
  bench = await Bench.open({
    dist,
    frames: true,
    spectrum: true,
    silent: true,
    size: { width: 320, height: 180 },
  })
  const track = bench.entry('any', { body: noise({ seconds: 5, db: -20, seed: 3 }) })
  await bench.start()
  await bench.tell([track])
  await bench.until({ type: 'started', play: track.play })
  await bench.pause(200) // the picture is given the sound
}

async function byGrid(): Promise<void> {
  const body = song({ bpm: BPM, tick: 'low' })
  const track = bench.entry('beat', { body }, { to: 120, grid: gridOf({ bpm: BPM }) })
  await bench.tell([track])
  await bench.page.evaluate(() => {
    const place = { configurable: true, get: () => 119.9, set() {} }
    Object.defineProperty(HTMLMediaElement.prototype, 'currentTime', place)
  })
  await bench.until({ type: 'started', play: track.play }, 30)
  await bench.pause(9000) // the one before it is over
}

async function seen(
  flies: string,
  light: string,
  after = 0,
  track = false,
  heard?: Heard,
): Promise<number[][]> {
  await bench.tell([], { look: { flies, scene: LOOKS[flies] as string, light } })
  return brightness(bench, SECONDS, after, track, heard)
}

describe('test_probe_MX_11_no_more_than_three_flashes', () => {
  beforeAll(() => open())
  afterAll(() => bench?.close())

  it.each(PAIRS.map((pair, i) => [...pair, i] as const))('%s, %s', async (flies, light, i) => {
    const frames = await seen(flies, light, i)
    const lights = frames.map((cells) => cells.reduce((a, b) => a + b) / cells.length)
    const [low, high] = [Math.min(...lights), Math.max(...lights)]
    console.log(
      `${flies}, ${light}: ${byThree(frames)}; light ${low.toFixed(3)} to ${high.toFixed(3)}`,
    )
    expect(low).toBeGreaterThan(0.001) // a picture there is
    expect(rises(frames), strengths(frames)).toBeLessThanOrEqual(MOST)
  })
})

// The beat comes from the grid of the track, four a second, and what is heard goes on and off in
// step with it: with no limit on it the light would go by every one. Looked at twice: the light
// alone, by the strict count, and the picture as it goes out, with the wings.
describe.each([
  ['the light alone', RISE],
  ['the picture with its wings', MOVING],
])('test_probe_MX_23_flashes_by_the_grid, %s', (_what, rise) => {
  beforeAll(async () => {
    await (rise === RISE ? planted([STILL], open) : open())
    await byGrid()
  })
  afterAll(() => bench?.close())

  it.each(PAIRS.map((pair, i) => [...pair, i] as const))('%s, %s', async (flies, light, i) => {
    const frames = await seen(flies, light, i, true, inStep(BPM / 60))
    console.log(`${flies}, ${light}, by the grid: ${byThree(frames)}`)
    expect(rises(frames, undefined, rise), strengths(frames, undefined, rise)).toBeLessThanOrEqual(
      MOST,
    )
  })

  it.skipIf(PART === 'second' || rise !== RISE)('goes by it', async () => {
    // the turns of the light are a third of a second apart: every other beat of the four
    const found = jumps(await seen('plain', 'show', PAIRS.length, true, steady))
    console.log(`plain, show, a sound with no beat: the light jumps at ${found.join(' ')}`)
    expect(found.length).toBeGreaterThanOrEqual(2 * SECONDS - 1)
    const off = found.filter((at) => Math.abs(at - 15 * Math.round(at / 15)) > 1)
    expect(off, 'out of step with the grid').toEqual([])
  })
})

describe.skipIf(PART === 'first')('the count of the flashes', () => {
  afterAll(() => bench?.close())

  it('sees it when the limits are taken away', async () => {
    await planted([STILL, ...NO_LIMITS], open)
    const heard = await seen('plain', 'show')
    console.log(`no limits, plain, show: ${byThree(heard)}`)
    expect(rises(heard)).toBeGreaterThan(MOST)
    await byGrid()
    const loose: number[] = []
    for (const [i, flies] of ['plain', 'golden'].entries()) {
      const frames = await seen(flies, 'show', i + 1, true, inStep(BPM / 60))
      console.log(`no limits, ${flies}, show, by the grid: ${strengths(frames, undefined, MOVING)}`)
      expect(rises(frames), strengths(frames)).toBeGreaterThan(MOST)
      loose.push(rises(frames, undefined, MOVING))
    }
    // the looser count sees it, too, though not in every film: what is over it depends on the pose
    expect(Math.max(...loose)).toBeGreaterThan(MOST)
  })
})
