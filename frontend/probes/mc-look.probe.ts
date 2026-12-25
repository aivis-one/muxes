// The bubble of the fly: that every phrase with any name has room in it, by the letters Chrome
// itself draws; and that the fly moves while it speaks.

import { writeFileSync } from 'node:fs'
import { chromium, type Browser } from 'playwright-core'
import { afterEach, describe, expect, it } from 'vitest'
import { build, type Rollup } from 'vite'
import type { Bubble } from '../src/screen/mc/bubble'
import type { Rect } from '../src/screen/show/stage/layout.js'
import { Bench, CHROME, phrases } from './bench'

const SIZES = [
  [1280, 720],
  [1920, 1080],
  [1024, 768],
  [768, 1024],
] as const
const NAMES = [
  'я',
  'Щ'.repeat(50),
  'Ж'.repeat(24) + ' ' + 'Ш'.repeat(25),
  'WWWWW '.repeat(8) + 'WW',
  '🎄'.repeat(50),
  'حبيبي يا نور العين '.repeat(2).trim(),
  '愛'.repeat(50),
]

declare global {
  interface Window {
    parts: {
      createBubble(root: HTMLElement): Bubble
      layout(w: number, h: number): { u: number; now: Rect; bubble: Rect }
      css: string
    }
  }
}

const ENTRY = `
import css from '/src/screen/screen.css?inline'
import { createBubble } from '/src/screen/mc/bubble'
import { layout } from '/src/screen/show/stage/layout.js'
window.parts = { createBubble, layout, css }`

async function parts(): Promise<string> {
  const made = (await build({
    configFile: false,
    logLevel: 'silent',
    plugins: [
      {
        name: 'entry',
        resolveId: (id) => (id === 'parts' ? id : null),
        load: (id) => (id === 'parts' ? ENTRY : null),
      },
    ],
    build: { write: false, rollupOptions: { input: 'parts', output: { format: 'iife' } } },
  })) as Rollup.RollupOutput
  return made.output[0].code
}

let bench: Bench | null = null
let browser: Browser | null = null
afterEach(async () => {
  await bench?.close()
  await browser?.close()
  bench = browser = null
})

describe('the bubble', () => {
  it('test_probe_MX_14_the_bubble_has_room_for_all', async () => {
    browser = await chromium.launch({ executablePath: CHROME })
    const script = await parts()
    const given = { names: NAMES, lines: phrases.all.map(({ line }) => line) }
    for (const [width, height] of SIZES) {
      const page = await browser.newPage({ viewport: { width, height } })
      await page.setContent('<!doctype html><body><div class="screen"></div>')
      await page.addScriptTag({ content: script })
      const found = await page.evaluate(({ names, lines }) => {
        const { createBubble, layout, css } = window.parts
        const root = document.querySelector('.screen') as HTMLElement
        root.append(Object.assign(document.createElement('style'), { textContent: css }))
        const { u, bubble: at, now } = layout(innerWidth, innerHeight)
        root.style.setProperty('--u', `${u}px`)
        const bubble = createBubble(root)
        bubble.arrange(at, u)
        const speech = root.querySelector('.screen-speech') as HTMLElement
        const words = root.querySelector('.screen-words') as HTMLElement
        const bad: string[] = []
        let least = Infinity
        for (const line of lines) {
          for (const name of names) {
            const guest = Array.from(name).slice(0, 20).join('') // as titles.py cuts it
            const text = line.replace('{guest}', guest).replace(/\{\w+\}/g, name)
            bubble.say(text)
            const box = speech.getBoundingClientRect()
            const inner = words.getBoundingClientRect()
            const size = parseFloat(words.style.fontSize)
            least = Math.min(least, size)
            const fits =
              box.left >= at.x - 0.5 &&
              box.right <= innerWidth &&
              box.top >= at.y - 0.5 &&
              box.bottom <= at.y + at.h + 0.5 &&
              inner.bottom <= box.bottom &&
              words.scrollWidth <= words.clientWidth &&
              box.left > now.x + now.w
            if (!fits) bad.push(`${size}px ${text}`)
            if (!line.includes('{')) break
          }
        }
        return { bad, least, u, count: lines.length }
      }, given)
      console.log(`${width}x${height}: the least letters ${found.least}px, u ${found.u.toFixed(1)}`)
      expect(found.count).toBeGreaterThan(200)
      expect(found.bad).toEqual([])
      expect(found.least).toBeGreaterThan(found.u * 2) // to be read from the dance floor
      await page.close()
    }
  })
})

describe('the fly', () => {
  // The same frames, of the same silence: only one of them has something to say.
  async function drawn(second: number): Promise<{ picture: string; words: string | null }> {
    const size = { width: 640, height: 360 }
    bench = await Bench.open({ frames: true, spectrum: true, size })
    const track = bench.entry(
      'a',
      { body: (await import('./tones')).noise({ seconds: 90, db: -30, seed: 3 }) },
      { to: 90 },
    )
    await bench.tell([], { playing: { ...track, second } })
    await bench.start()
    await bench.until({ type: 'started', play: track.play })
    await bench.pause(700)
    // while the frames are drawn the page does nothing else, and the bubble stays
    const words = (await bench.text('words')) || null
    const picture = await bench.page.evaluate(() => {
      for (let i = 0; i < 40; i++) window.draw(1_000_000 + (i * 1000) / 30)
      return (document.querySelector('.screen > canvas') as HTMLCanvasElement).toDataURL()
    })
    if (process.env.SCREEN_KEEP) {
      const file = `${process.env.SCREEN_KEEP}/fly-${second ? 'silent' : 'speaks'}.png`
      writeFileSync(file, Buffer.from(picture.split(',')[1] as string, 'base64'))
    }
    await bench.close()
    bench = null
    return { picture, words }
  }

  it('moves while it speaks, and only then', async () => {
    const [speaks, silent, same] = [await drawn(0), await drawn(40), await drawn(41)]
    expect(speaks.words).toContain('name of a')
    expect(silent.words).toBeNull()
    expect(silent.picture === same.picture).toBe(true)
    expect(speaks.picture === silent.picture).toBe(false)
  })
})
