import { afterAll, beforeAll, describe, expect, it } from 'vitest'
import { Bench } from './bench'
import { MOST, brightness, rises } from './light'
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

async function seen(flies: string, light: string, after = 0, track = false): Promise<number[][]> {
  await bench.tell([], { look: { flies, scene: LOOKS[flies] as string, light } })
  return brightness(bench, SECONDS, after, track)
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

// The beat comes from the grid of the track, four a second, and what is heard goes on and off as
// before: with no limit on it the light would go by every one.
describe('test_probe_MX_23_flashes_by_the_grid', () => {
  const bpm = 240
  beforeAll(async () => {
    await open()
    const body = song({ bpm, tick: 'low' })
    const track = bench.entry('beat', { body }, { to: 120, grid: gridOf({ bpm }) })
    await bench.tell([track])
    await bench.until({ type: 'started', play: track.play }, 30)
    await bench.pause(9000) // the one before it is over
  })
  afterAll(() => bench?.close())

  it.each(PAIRS.map((pair, i) => [...pair, i] as const))('%s, %s', async (flies, light, i) => {
    const most = rises(await seen(flies, light, i, true))
    console.log(`${flies}, ${light}, by the grid: ${most} rises`)
    expect(most).toBeLessThanOrEqual(MOST)
  })

  it.skipIf(PART === 'second')('goes by it', async () => {
    // 60 beats a minute, and what is heard has a kick six times a second
    const slow = gridOf({ bpm: 60 })
    const body = song({ bpm: 60, tick: 'low' })
    const track = bench.entry('slow', { body }, { to: 120, grid: slow })
    await bench.tell([track])
    await bench.page.evaluate(() => {
      const place = { configurable: true, get: () => 119.9, set() {} }
      Object.defineProperty(HTMLMediaElement.prototype, 'currentTime', place)
    })
    await bench.until({ type: 'started', play: track.play }, 30)
    await bench.pause(9000)
    expect(rises(await seen('plain', 'show', 9, true))).toBeLessThan(MOST)
  })
})

describe.skipIf(PART === 'first')('the count of the flashes', () => {
  afterAll(() => bench?.close())

  // The hearing of a kick has a pause of its own, so one limit taken away is not seen: both go.
  it('sees it when the limits are taken away', async () => {
    const defects: Edit[] = [
      ['fly/beat.js', 'since > 0.28', 'since > 0'],
      ['stage/club.js', 'since >= gap) {', 'since >= 0) {'],
    ]
    await planted(defects, async (dist) => {
      await open(dist)
      expect(rises(await seen('plain', 'show'))).toBeGreaterThan(MOST)
    })
  })
})
