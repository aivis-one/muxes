// The light of midnight, by the whole picture, and what is read on it. See light.ts for what
// a rise is.
//
// CI takes the fireworks and the digits by their whole length, fifteen frames a second, and
// the worst of the finale, where the donor was over the limit, with the club, thirty. SCREEN_MIDNIGHT=all
// takes every look from the first digit to the last rocket, thirty frames a second, and the
// finale by three chances: an hour and more.

import { mkdirSync, writeFileSync } from 'node:fs'
import { afterEach, describe, expect, it } from 'vitest'
import { Bench } from './bench'
import { MOST, byThree, rises, strengths } from './light'
import { planted, type Edit } from './plant'
import { noise } from './tones'
import { SCALE, SIZE, film, type Film, type Frame } from './whole'

const PART = process.env.SCREEN_MIDNIGHT || 'both'
if (!['first', 'second', 'both', 'all'].includes(PART)) throw new Error(`SCREEN_MIDNIGHT=${PART}`)
const LOOKS: Record<string, string> = {
  'new-year': 'winter',
  neon: 'neon-club',
  golden: 'golden-hall',
  plain: 'plain',
}
const ASKED = process.env.SCREEN_LOOKS?.split(',') ?? Object.keys(LOOKS)
const FINALE = { from: 48, to: 62 }
const CHANCE = 3
const START = -15.5

declare global {
  interface Window {
    waits: { from: number; to: number }[]
  }
}

// How long each rocket waits for its turn, written down by a build of the probe's.
const WRITTEN: Edit[] = [
  [
    'midnight/sky.js',
    'made.initExplosion = (x, y, hue) => made.explosions.push({',
    `const waits = (window.waits ??= []);
    made.initExplosion = (x, y, hue, one = { from: performance.now(), to: NaN }) => waits.push(one) && made.explosions.push({`,
  ],
  ['midnight/sky.js', 'burst(x, y, hue);', 'burst(x, y, hue); one.to = performance.now();'],
]

let bench: Bench | undefined
afterEach(async () => {
  await bench?.close()
  bench = undefined
})

async function filmed(dist: string, look: string, seed: number, cut: Film): Promise<Frame[]> {
  const webgl = cut.stage
  bench = await Bench.open({ dist, seed, webgl, spectrum: true, size: SIZE, scale: SCALE })
  const track = bench.entry('any', { body: noise({ seconds: 120, db: -20, seed: 3 }) }, { to: 120 })
  await bench.page.evaluate(() => (document.querySelector('.screen-start') as HTMLElement).click())
  const worn = { look: { flies: look, scene: LOOKS[look] as string, light: 'show' } }
  await bench.tell([track], worn)
  const story = () => bench?.pass(0.1).then(() => bench?.story())
  await expect.poll(story).toEqual([`started ${track.play}`])
  await bench.pass(0.5, true) // the look is put on
  // and a kick, so that the turn of the club has just been taken when its frames stop
  await bench.page.evaluate(() => window.heard.fill(230))
  await bench.pass(0.1, true)
  await bench.tell([], { ...worn, midnight: await bench.midnight(-START) })
  return film(bench, START, cut)
}

const cellsOf = (frames: Frame[]): number[][] => frames.map(({ cells }) => cells)
const mostOf = (frames: Frame[], fps: number): number => rises(cellsOf(frames), fps)

// The worst of the queue in the seconds that were filmed: how many wait together, and how long
// one does. Before them the stage was not drawn, and its turn stood.
async function queue(seconds: number) {
  const all =
    (await bench?.page.evaluate(
      (ms) => window.waits.filter(({ from }) => from > performance.now() - ms),
      seconds * 1000,
    )) ?? []
  const done = all.filter(({ to }) => to !== null && !Number.isNaN(to))
  const together = all.map(
    ({ from }) => all.filter((o) => o.from <= from && !(o.to <= from)).length,
  )
  // Bursts of one frame of the stage are one light, and it is drawn here at every other step
  // of the fireworks. Between two lights there is a turn.
  const moments = done.map(({ to }) => to).sort((a, b) => a - b)
  const apart = moments.map((at, i) => at - (moments[i - 1] ?? -Infinity)).filter((ms) => ms > 40)
  return {
    closest: Math.min(...apart) / 1000,
    bursts: done.length,
    together: Math.max(0, ...together),
    longest: Math.max(0, ...done.map(({ from, to }) => to - from)) / 1000,
  }
}

describe('test_probe_MX_13_no_more_than_three_flashes', () => {
  it.runIf(PART === 'first' || PART === 'both')(
    'the fireworks and the digits, all along',
    async () => {
      const frames = await filmed('dist', 'plain', 1, { from: -12, to: 62, fps: 15, stage: false })
      expect(frames.length).toBeGreaterThan(1100)
      const lights = frames.map(({ cells }) => Math.max(...cells))
      expect(Math.max(...lights)).toBeGreaterThan(0.1) // there is something to count
      const most = mostOf(frames, 15)
      console.log(`the fireworks and the digits: ${byThree(cellsOf(frames), 15)}`)
      expect(most, strengths(cellsOf(frames), 15)).toBeLessThanOrEqual(MOST)
    },
  )

  it.runIf(PART === 'second' || PART === 'both')('the finale with the club', async () => {
    await planted(WRITTEN, async (dist) => {
      const frames = await filmed(dist, 'plain', CHANCE, { from: 50, to: 58, fps: 30, stage: true })
      const most = mostOf(frames, 30)
      const { bursts, together, longest, closest } = await queue(8)
      console.log(
        `the finale: ${byThree(cellsOf(frames))}; of ${bursts} rockets ${together} wait together, ${longest.toFixed(2)} s`,
      )
      expect(most, strengths(cellsOf(frames))).toBeLessThanOrEqual(MOST)
      expect(bursts).toBeGreaterThan(20)
      expect(longest).toBeLessThan(0.45) // the queue is gone in one turn
      expect(closest).toBeGreaterThan(0.38)
      expect(together).toBeLessThan(8)
      // before the film no frame of the stage was drawn: the rockets did not wait for one
      expect((await queue(1_000)).longest).toBeLessThan(1)
    })
  })

  // The donor's rockets wait for nothing, and it has four rises in a second by one chance of
  // two: for a defect that is seen by any, the club is let off its limit too.
  it.runIf(PART === 'first' || PART === 'both')('sees a light with no limit', async () => {
    const defects: Edit[] = [
      ['midnight/sky.js', 'if (!mayBurst()) return;', ''],
      ['fly/beat.js', 'since > 0.28', 'since > 0'],
      ['stage/club.js', 'since >= gap) {', 'since >= 0) {'],
    ]
    await planted(defects, async (dist) => {
      const frames = await filmed(dist, 'plain', CHANCE, {
        from: 54,
        to: 56.5,
        fps: 30,
        stage: true,
      })
      expect(mostOf(frames, 30)).toBeGreaterThan(MOST)
    })
  })

  const all = ASKED.flatMap((look) => [1, 3, 4].map((seed) => [look, seed] as const))
  it.runIf(PART === 'all').each(all)(
    'all of it: %s, chance %d',
    async (look, seed) => {
      await planted(WRITTEN, async (dist) => {
        const cut = seed === 1 ? { from: -14, to: 62 } : FINALE
        const at = process.env.SCREEN_KEEP
        if (at) mkdirSync(at, { recursive: true })
        const keep = (t: number, png: Buffer): void => {
          const second = [-9.5, -0.5, 0.5, 2, 5.2, 10, 33, 55].find((s) => Math.abs(s - t) < 0.01)
          if (at && second !== undefined && seed === 1) {
            writeFileSync(`${at}/midnight-${look}-${second}.png`, png)
          }
        }
        const frames = await filmed(dist, look, seed, { ...cut, fps: 30, stage: true, keep })
        const parts = [
          [-14, 0],
          [0, 25],
          [25, 48],
          [48, 62],
        ].map(([a, b]) => {
          const some = frames.filter(({ t }) => t >= (a as number) && t < (b as number))
          return some.length > 30 ? String(mostOf(some, 30)) : '-'
        })
        const { bursts, together, longest } = await queue(cut.to - cut.from)
        console.log(
          `TABLE ${look} ${seed} | ${parts.join(' | ')} | ${bursts} ${together} ${longest.toFixed(2)} | ${byThree(cellsOf(frames))}`,
        )
        expect(mostOf(frames, 30), strengths(cellsOf(frames))).toBeLessThanOrEqual(MOST)
      })
    },
    3_600_000,
  )
})
