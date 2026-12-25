// Midnight with a part of it broken: the others go on, and the music comes back all the same.

import { afterEach, describe, expect, it } from 'vitest'
import { Bench } from './bench'
import { planted } from './plant'
import { noise } from './tones'

let bench: Bench
afterEach(() => bench?.close())

describe('midnight', () => {
  it('test_probe_MX_13_a_part_that_fails', async () => {
    const plants: [string, string, string, string][] = [
      ['the digits', 'midnight/view.js', '    update(t, year) {', '.mn'],
      ['the fireworks', 'midnight/sky.js', '    launch(n) {', '.mn-sky'],
      ['the sounds', 'midnight/sound.js', '    tick(n) {', ''],
      ['the glasses', 'midnight/flies.js', '    step(t) {', ''],
    ]
    for (const [name, file, line, part] of plants) {
      const defect = `${line}\nthrow new TypeError('planted')\n`
      await planted([[file, line, defect]], async (dist) => {
        const webgl = name === 'the glasses' // there are no flies without it
        bench = await Bench.open({ seed: 5, dist, webgl, size: { width: 320, height: 180 } })
        const track = bench.entry(
          'a',
          { body: noise({ seconds: 60, db: -20, seed: 3 }) },
          { to: 60 },
        )
        await bench.page.evaluate(() =>
          (document.querySelector('.screen-start') as HTMLElement).click(),
        )
        await bench.tell([track])
        await expect
          .poll(() => bench.pass(0.2).then(() => bench.story()))
          .toEqual([`started ${track.play}`])
        await bench.rehearse('one')
        await bench.pass(17) // two seconds after midnight
        const there = await bench.page.evaluate(() => [
          document.querySelectorAll('.mn').length,
          document.querySelectorAll('.mn-sky').length,
        ])
        expect([name, there]).toEqual([name, [part === '.mn' ? 0 : 1, part === '.mn-sky' ? 0 : 1]])
        const playing = await bench.position()
        await bench.pause(300)
        await bench.pass(0.2)
        expect(await bench.position()).toBe(playing) // the music rests
        await bench.pass(26)
        await bench.pause(500)
        await bench.pass(0.2)
        expect(await bench.position()).toBeGreaterThan(playing) // and is back
        expect(bench.own()).toContain('a part of midnight is left out: TypeError')
        expect(bench.own()).not.toContain('uncaught')
        await bench.close()
      })
    }
  })
})
