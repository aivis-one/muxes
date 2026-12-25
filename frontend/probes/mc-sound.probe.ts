// The voice of the fly over the music, by what comes out of the loudspeakers.

import { readFileSync, writeFileSync } from 'node:fs'
import { chromium, type Browser } from 'playwright-core'
import { afterEach, describe, expect, it } from 'vitest'
import { Bench, CHROME } from './bench'
import { db, tenthsOf } from './loudness'
import { noise, wav } from './tones'

let bench: Bench | null = null
let browser: Browser | null = null
afterEach(async () => {
  await bench?.close()
  await browser?.close()
  bench = browser = null
})

// What is above 9 kHz: there the voice has nothing, and the music alone is heard.
function above(samples: Float32Array, rate: number): Float32Array {
  const [w, q] = [(2 * Math.PI * 9000) / rate, 0.707]
  const [cos, alpha] = [Math.cos(w), Math.sin(w) / (2 * q)]
  let sound = samples
  for (let turn = 0; turn < 3; turn++) {
    const out = new Float32Array(sound.length)
    let [x1, x2, y1, y2] = [0, 0, 0, 0]
    sound.forEach((x, i) => {
      const y =
        (((1 + cos) / 2) * (x - 2 * x1 + x2) + 2 * cos * y1 - (1 - alpha) * y2) / (1 + alpha)
      ;[x2, x1, y2, y1] = [x1, x, y1, y]
      out[i] = y
    })
    sound = out
  }
  return sound
}

const mean = (some: (number | null)[]): number => {
  const known = some.filter((each) => each !== null)
  return db(known.reduce((a, b) => a + b, 0) / known.length)
}

describe('the sound', () => {
  it('test_probe_MX_14_the_voice_over_the_music', async () => {
    bench = await Bench.open({ webgl: false, tap: true })
    const next = [0, 1].map((i) =>
      (bench as Bench).entry(
        `track-${i}`,
        { body: noise({ seconds: 40, db: -14, seed: 7 + i * 1000 }) },
        { to: 40, loudness: -20 },
      ),
    )
    // when the bubble came and went, by the clock of the sound's own page
    await bench.page.evaluate(() => {
      const bubble = document.querySelector('.screen-bubble') as HTMLElement
      const seen: { at: number; on: boolean }[] = []
      Object.assign(window, { seen })
      new MutationObserver(() => {
        seen.push({ at: performance.now() / 1000, on: !bubble.hidden })
      }).observe(bubble, { attributeFilter: ['hidden'] })
    })
    await bench.start()
    await bench.tell(next)
    await bench.until({ type: 'started', play: next[1]?.play as string }, 60)
    await bench.pause(22_000)
    const [first, second] = (await bench.events()).filter(({ type }) => type === 'started')
    const { parts, rate, seen } = await bench.page.evaluate(() => ({
      rate: window.rate,
      seen: (window as unknown as { seen: { at: number; on: boolean }[] }).seen,
      parts: window.output.map(({ at, samples }) => ({ at, samples: Array.from(samples) })),
    }))
    const from = parts[0]?.at ?? 0
    const last = parts.at(-1) as (typeof parts)[number]
    const samples = new Float32Array(last.at + last.samples.length - from)
    for (const part of parts) samples.set(part.samples, part.at - from)
    if (process.env.SCREEN_KEEP) {
      writeFileSync(`${process.env.SCREEN_KEEP}/voice.wav`, wav(samples, rate))
    }

    // a word at once for the first; for the second at the start of its fade
    const words = seen.filter(({ on }) => on).map(({ at }) => at)
    expect(words[0]! - first!.at).toBeLessThan(1)
    const inFade = words.find((at) => at >= second!.at)!
    expect(inFade - second!.at).toBeLessThan(15)
    const gaps = words.slice(1).map((at, i) => at - words[i]!)
    expect(Math.min(...gaps)).toBeGreaterThan(14.9)

    const all = tenthsOf([{ at: 0, samples }], rate)
    const high = tenthsOf([{ at: 0, samples: above(samples, rate) }], rate)
    // the sound begins with the first track, and the first words with it
    const zero = all.findIndex((energy) => energy !== null && db(energy) > -40)
    const tenth = (at: number): number => zero + Math.round((at - first!.at) * 10)
    const level = (some: (number | null)[], at: number, seconds: number): number =>
      mean(some.slice(tenth(at), tenth(at + seconds)))
    const usual = level(high, words[0]! + 12, 5)
    const wide = level(all, words[0]! + 12, 5)
    const found = [words[0]!, inFade].map((at) => ({
      down: level(high, at + 0.6, 1.4) - usual,
      heard: level(all, at + 0.6, 1.4) - wide,
      back: level(high, at + 8, 1.5) - usual,
    }))
    const [alone, fade] = found as [(typeof found)[0], (typeof found)[0]]
    const peak = samples.reduce((most, x) => Math.max(most, Math.abs(x)), 0)
    console.log(JSON.stringify({ alone, fade, peak }))
    expect(alone.down).toBeLessThan(-3.5)
    expect(alone.down).toBeGreaterThan(-4.5)
    expect(alone.heard).toBeGreaterThan(alone.down + 0.7) // there is a voice in what is left
    // the basses change hands there, and the limiter lets a little more of the rest go by
    expect(fade.down).toBeLessThan(-2)
    expect(fade.down).toBeGreaterThan(-5)
    for (const { back } of found) expect(Math.abs(back)).toBeLessThan(1.5)
    expect(peak).toBeLessThan(1)
  })

  // The ceiling stands after everything, all the evening long: where nobody speaks, the music
  // is to pass it as if it were not there.
  it('test_probe_MX_14_the_music_alone_is_as_it_was', async () => {
    browser = await chromium.launch({ executablePath: CHROME })
    const page = await browser.newPage()
    const source = readFileSync('src/screen/show/audio/out.js', 'utf-8')
    const content = `${source}\nwindow.createWayOut = createWayOut`
    await page.addScriptTag({ type: 'module', content })
    await page.waitForFunction(() => 'createWayOut' in window)
    const found = await page.evaluate(async () => {
      const { createWayOut } = window as unknown as typeof import('../src/screen/show/audio/out.js')
      const rate = 48_000
      const seconds = 10
      // a kick twice a second, a bass, a chord and a hiss
      const song = new Float32Array(rate * seconds)
      let state = 5
      song.forEach((_, i) => {
        const t = i / rate
        const beat = t % 0.5
        state = (state * 48271) % 2147483647
        const kick =
          Math.sin(2 * Math.PI * (50 * beat + 12 * (1 - Math.exp(-beat * 30)))) *
          Math.exp(-beat * 9)
        const bass = Math.sin(2 * Math.PI * 82 * t) * 0.35
        const chord =
          [330, 415, 494].reduce((sum, hz) => sum + Math.sin(2 * Math.PI * hz * t), 0) * 0.09
        const hiss = (state / 1073741823.5 - 1) * 0.35 * Math.exp(-((t % 0.25) * 25))
        song[i] = kick * 0.7 + bass + chord + hiss
      })
      async function render(level: number, isNew: boolean): Promise<Float32Array> {
        const context = new OfflineAudioContext(1, song.length, rate)
        const player = context.createBufferSource()
        const buffer = context.createBuffer(1, song.length, rate)
        buffer.copyToChannel(song, 0)
        player.buffer = buffer
        const gain = context.createGain()
        gain.gain.value = level
        const limiter = context.createDynamicsCompressor()
        limiter.threshold.value = -2
        limiter.knee.value = 0
        limiter.ratio.value = 20
        limiter.attack.value = 0.003
        limiter.release.value = 0.25
        player.connect(gain).connect(limiter)
        limiter.connect(isNew ? createWayOut(context).music : context.destination)
        player.start()
        return (await context.startRendering()).getChannelData(0)
      }
      const rows = []
      for (const [name, peak] of [
        ['quiet', 0.3],
        ['usual', 1],
        ['two tracks at once', 1.6],
        ['too loud', 3],
      ] as const) {
        const top = song.reduce((most, x) => Math.max(most, Math.abs(x)), 0)
        const [before, after] = [await render(peak / top, false), await render(peak / top, true)]
        let [most, worst, count] = [0, 0, 0]
        before.forEach((x, i) => {
          most = Math.max(most, Math.abs(x))
          // what was over 1 the loudspeakers cut off as it was
          const off = Math.abs(Math.max(-1, Math.min(1, x)) - after[i]!)
          worst = Math.max(worst, off)
          if (off > 1e-5) count++
        })
        rows.push({ name, peak: most, worst, count, of: before.length })
      }
      return rows
    })
    console.log(found.map((row) => JSON.stringify(row)).join('\n'))
    for (const { peak, worst, count, of } of found) {
      // -100 dB: less than 16 bits have
      if (peak < 0.97) expect([worst < 1e-5, count]).toEqual([true, 0])
      // what jumps over the limiter was at the edge before, and is rounded there now
      expect(worst).toBeLessThan(0.03)
      expect(count / of).toBeLessThan(0.003)
    }
    expect(found.filter(({ peak }) => peak < 0.97).map(({ name }) => name)).toEqual([
      ...['quiet', 'usual'],
    ])
  })
})
