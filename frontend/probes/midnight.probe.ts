// Midnight as people have it: by the server's time, once, with the music away and back. The
// light of it is whole.probe.ts.

import { writeFileSync } from 'node:fs'
import { afterEach, describe, expect, it } from 'vitest'
import { Bench, NOON, texts, type Options } from './bench'
import { db, tenthsOf, type Part } from './loudness'
import { noise, tone, wav } from './tones'

let bench: Bench
afterEach(() => bench?.close())

const VIRTUAL: Options = { webgl: false, seed: 5 }
const SOON = texts.midnight_soon

// What is read from the back of the room.
const seen = () =>
  bench.page.evaluate(() => {
    const text = (part: string) => document.querySelector(`.screen ${part}`)?.textContent ?? null
    const root = document.querySelector('.mn')
    return {
      soon: text('.mn-soon'),
      digit: text('.mn-digit'),
      stage: root?.className.replace('mn mn-', '') ?? null,
      year: root ? `${text('.mn-same')}${text('.mn-new')}` : null,
      greeting: text('.mn-greet'),
    }
  })
const NOTHING = { soon: null, digit: null, stage: null, year: null, greeting: null }
const press = () =>
  bench.page.evaluate(() => (document.querySelector('.screen-start') as HTMLElement).click())

describe('midnight', () => {
  it('test_probe_MX_13_the_scene_and_the_music_back', async () => {
    // all of it, from 23:54 to 00:03, by the page's time
    bench = await Bench.open(VIRTUAL)
    await bench.tell([], { midnight: await bench.midnight(360) })
    await bench.pass(59.5)
    expect(await seen()).toEqual(NOTHING)
    await bench.pass(1)
    expect(await seen()).toMatchObject({ ...NOTHING, soon: `${SOON} 5:00` })
    await bench.pass(284)
    expect(await seen()).toMatchObject({ soon: `${SOON} 0:16`, stage: null })
    await bench.pass(6)
    expect(await seen()).toMatchObject({ soon: null, digit: '10', stage: 'counting' })
    await bench.pass(9)
    expect(await seen()).toMatchObject({
      digit: '1',
      year: '2027',
      greeting: texts.midnight_greeting,
    })
    await bench.pass(2)
    expect(await seen()).toMatchObject({ digit: null, stage: 'turn' })
    await bench.pass(4)
    expect(await seen()).toMatchObject({ stage: 'high' })
    expect(await bench.page.locator('.mn-sky').count()).toBe(1)
    await bench.pass(21)
    expect(await seen()).toEqual(NOTHING)
    expect(await bench.page.locator('.mn-sky').count()).toBe(1) // the sky goes on
    await bench.pass(50)
    expect(await bench.page.locator('.mn-sky, .mn, .midnight').count()).toBe(0)
    await bench.pass(120)
    expect(await seen()).toEqual(NOTHING)
    expect(bench.own()).not.toMatch(/left out|uncaught/)
    await bench.close()

    // and by the loudspeakers, from its fifteenth second before to its thirty-fifth after
    bench = await Bench.open({ webgl: false, tap: true, silent: true })
    const PITCH = 5_200 // the music is one tone, and nothing of midnight is as high for long
    const track = bench.entry('tone', { body: tone(PITCH, 90, -20) }, { to: 90, loudness: -20 })
    const following = bench.entry('next', { body: tone(PITCH, 20, -20) }, { to: 20 })
    await bench.start()
    const midnight = await bench.midnight(18)
    await bench.tell([track, following], { midnight })
    await bench.until({ type: 'started', play: track.play })
    // by the page's own clock, both: `until` sees it late, and the page was some seconds old
    // when midnight was set, more of them on a busy machine
    const from = (await bench.events()).find(({ type }) => type === 'started')?.at ?? NaN
    const moment = (midnight.at - NOON) / 1000
    await bench.pause(53_000)
    expect(await bench.story()).toEqual([`started ${track.play}`]) // the same track goes on
    const { parts, rate } = await heard()
    const music = tenthsOf(parts, rate, PITCH)
    const all = tenthsOf(parts, rate)
    if (process.env.SCREEN_KEEP) keep(parts, rate)
    // a second that is counted from midnight -> the tenth of the recording
    const zero =
      Math.round((moment - from) * 10) + music.findIndex((e) => e !== null && db(e) > -30)
    const level = (tenths: (number | null)[], a: number, b: number): number => {
      const some = tenths.slice(zero + a * 10, zero + b * 10).filter((each) => each !== null)
      expect(some.length).toBeGreaterThan((b - a) * 5)
      return db(some.reduce((x, y) => x + y, 0) / some.length)
    }
    const before = level(music, -15, -13)
    const silence = level(music, -9, 24) - before
    console.log(`the music in its silence: ${silence.toFixed(1)} dB`)
    expect(silence).toBeLessThan(-40)
    expect(Math.abs(level(music, 31, 34) - before)).toBeLessThan(1)
    expect(level(all, -10, 0)).toBeGreaterThan(-40) // the ticks
    expect(level(all, 0.5, 4)).toBeGreaterThan(-25) // the bell
    // and the track went on from where it was, less what midnight took
    const second = (await bench.events()).filter((event) => event.type === 'position').at(-1)
    const spent = (second?.at ?? 0) - from - 35
    expect(Math.abs((second as { second: number }).second - spent)).toBeLessThan(2)
  })

  it('has its sounds with no music at all, by the press alone', async () => {
    bench = await Bench.open({ webgl: false, tap: true })
    await bench.start()
    await bench.tell([], { midnight: await bench.midnight(4) })
    await bench.pause(6_000)
    const { parts, rate } = await heard()
    const loudest = Math.max(...tenthsOf(parts, rate).map((energy) => db(energy ?? 0)))
    expect(loudest).toBeGreaterThan(-25)
  })

  it('cuts a fade: it ends unheard, and the new track sounds after', async () => {
    bench = await Bench.open(VIRTUAL)
    const [a, b] = ['a', 'b'].map((name) =>
      bench.entry(name, { body: noise({ seconds: 60, db: -20, seed: 3 }) }, { to: 60 }),
    )
    if (!a || !b) throw new Error('two tracks')
    await press()
    await bench.tell([a, b])
    const story = () => bench.pass(0.2).then(() => bench.story())
    await expect.poll(story).toEqual([`started ${a.play}`])
    await bench.held(2)
    await bench.tell([b], { midnight: await bench.midnight(16) })
    await bench.skip(a.play)
    await expect.poll(story).toEqual([`started ${a.play}`, `started ${b.play}`])
    await bench.pass(30)
    expect(await bench.text('current')).toBe('title of b')
    const resting = await bench.position()
    await bench.pause(300)
    await bench.pass(0.2)
    expect(await bench.position()).toBe(resting)
    await bench.pass(15)
    await bench.pause(500)
    await bench.pass(0.2)
    expect(await bench.position()).toBeGreaterThan(resting)
    expect(await story()).toHaveLength(2)
  })

  it('test_probe_MX_13_wrong_clocks', async () => {
    const HOUR = 3_600_000
    const cases: [string, Options, (() => Promise<unknown>)?][] = [
      ['an hour behind', { wall: NOON - HOUR }],
      ['a day ahead', { wall: NOON + 24 * HOUR }],
      ['another zone', { wall: NOON, zone: 'Pacific/Auckland' }],
      [
        'set in the middle',
        { wall: NOON },
        () => bench.page.evaluate(() => window.leap(-7_200_000)),
      ],
    ]
    for (const [name, options, middle] of cases) {
      bench = await Bench.open({ ...VIRTUAL, ...options })
      // the first snapshot was three seconds on its way, and the next one is a repetition
      const midnight = await bench.midnight(60)
      await bench.tell([], { version: 5, midnight, now: (await bench.now()) - 3_000 })
      await bench.pass(1)
      await bench.tell([], { version: 5, midnight: null })
      await bench.pass(51.5)
      expect([name, (await seen()).digit]).toEqual([name, '8'])
      await middle?.()
      await bench.pass(3)
      expect([name, (await seen()).digit]).toEqual([name, '5'])
      await bench.pass(5)
      expect([name, (await seen()).stage]).toEqual([name, 'turn'])
      await bench.close()
    }

    // the laptop slept from 23:59:00 to 00:00:30: the page's time stood
    bench = await Bench.open({ ...VIRTUAL, wall: NOON })
    await bench.tell([], { midnight: await bench.midnight(60) })
    await bench.pass(0.5)
    expect(await bench.page.evaluate(() => window.bench.refreshed)).toBe(0)
    bench.slept = 70_000
    await bench.page.evaluate(() => window.leap(70_000))
    await bench.pass(0.2)
    expect(await bench.page.evaluate(() => window.bench.refreshed)).toBe(1)
    await bench.tell([], { midnight: { at: (await bench.now()) - 10_700, year: 2027 } })
    await bench.pass(0.2)
    expect(await seen()).toMatchObject({ stage: 'high', year: '2027' })
  })

  it('test_probe_MX_13_midnight_with_no_network', async () => {
    bench = await Bench.open(VIRTUAL)
    await bench.tell([], { midnight: await bench.midnight(3_600) })
    await bench.pass(5)
    bench.down = true
    await bench.page.context().setOffline(true)
    await bench.page.evaluate(() => window.pass(3_000_000, false)) // fifty minutes
    await bench.pass(589.5)
    expect(await seen()).toMatchObject({ digit: '6' })
    await bench.pass(6)
    expect(await seen()).toMatchObject({ stage: 'turn', year: '2027' })
  })

  it('test_probe_MX_13_loaded_again', async () => {
    const cases: [number, object][] = [
      [-5, { digit: '5', stage: 'counting' }],
      [20, { digit: null, stage: 'high', year: '2027' }],
      [300, NOTHING],
    ]
    for (const [second, there] of cases) {
      bench = await Bench.open(VIRTUAL)
      await bench.tell([], { midnight: await bench.midnight(-second) })
      await bench.pass(0.2)
      expect([second, await seen()]).toMatchObject([second, there])
      // not pressed: the picture goes, and the button is there still, out of the way
      const button = await bench.page.locator('.screen-start').boundingBox()
      expect(button?.y ?? 0).toBeGreaterThan(second === 300 ? 0 : 300)
      if (second < 0) {
        expect(await bench.page.isVisible('.screen-warning')).toBe(false)
        await press()
        await bench.pass(0.2)
        expect(await bench.page.isVisible('.screen-start')).toBe(false)
      }
      await bench.pass(80)
      expect(await seen()).toEqual(NOTHING)
      await bench.close()
    }
    bench = await Bench.open({ webgl: false })
    expect(await bench.text('warning')).toBe(texts.screen_warning)
    expect(await bench.page.isVisible('.screen-warning')).toBe(true)
    await bench.start()
    expect(await bench.page.isVisible('.screen-warning')).toBe(false)
  })

  it('test_probe_MX_13_nothing_changes_midway', async () => {
    bench = await Bench.open({ seed: 5, size: { width: 320, height: 180 } })
    const [a, b] = ['a', 'b'].map((name) =>
      bench.entry(name, { body: tone(440, 200, -20) }, { to: 200 }),
    )
    if (!a || !b) throw new Error('two tracks')
    const plain = { flies: 'plain', scene: 'plain', light: 'show' }
    const neon = { flies: 'neon', scene: 'neon-club', light: 'show' }
    // how far the picture is from grey: the plain look is, the neon one is not
    const colour = async (): Promise<number> => {
      await bench.pass(0.5, true)
      return bench.page.evaluate(() => {
        window.pass(17, true)
        const small = Object.assign(document.createElement('canvas'), { width: 32, height: 18 })
        const pen = small.getContext('2d') as CanvasRenderingContext2D
        pen.drawImage(document.querySelector('.screen > canvas') as HTMLCanvasElement, 0, 0, 32, 18)
        const { data } = pen.getImageData(0, 0, 32, 18)
        let sum = 0
        for (let i = 0; i < data.length; i += 4) {
          const three = [data[i]!, data[i + 1]!, data[i + 2]!]
          sum += Math.max(...three) - Math.min(...three)
        }
        return sum / (data.length / 4)
      })
    }
    await press()
    await bench.tell([a, b], { look: plain })
    await expect
      .poll(() => bench.pass(0.2).then(() => bench.story()))
      .toEqual([`started ${a.play}`])
    await bench.held(2) // or the seconds that pass at once would look like a dead network
    const grey = await colour()

    await bench.rehearse('one')
    await bench.pass(27) // twelve seconds after midnight: the music rests
    await bench.tell([b], { look: neon })
    await bench.skip(b.play)
    await bench.skip(a.play)
    await bench.tell([b], { look: { ...neon, light: 'off' }, state: 'live' })
    await bench.pass(1)
    expect(await colour()).toBeLessThan(grey * 1.35)
    await bench.pass(30)
    expect(await bench.story()).toEqual([`started ${a.play}`]) // second 43: the music is back
    expect(await colour()).toBeLessThan(grey * 1.35)
    await bench.pass(33) // it is over
    expect(await colour()).toBeGreaterThan(grey * 1.5)
    await expect
      .poll(() => bench.pass(0.2).then(() => bench.story()))
      .toEqual([`started ${a.play}`, `started ${b.play}`])
  })
})

async function heard(): Promise<{ parts: Part[]; rate: number }> {
  return bench.page.evaluate(() => ({
    rate: window.rate,
    parts: window.output.map(({ at, samples }) => ({ at, samples: Array.from(samples) })),
  }))
}

function keep(parts: Part[], rate: number): void {
  const from = parts[0]?.at ?? 0
  const last = parts.at(-1) as Part
  const samples = new Float32Array(last.at + last.samples.length - from)
  for (const part of parts) samples.set(part.samples, part.at - from)
  writeFileSync(`${process.env.SCREEN_KEEP}/midnight.wav`, wav(samples, rate))
}
