// The code on the screen, read from a picture of the whole screen by a reader of another hand
// (jsqr): at two sizes, in the four looks. And how small it may be to be read still, which
// says how far a telephone may stand.

import { writeFileSync } from 'node:fs'
import type { Page } from 'playwright-core'
import { afterEach, describe, expect, it } from 'vitest'
import { Bench } from './bench'

const LINK = 'https://t.me/muxes_party_bot?start=AbCdEf123456'
const SIZES = [
  { width: 1280, height: 720 },
  { width: 1920, height: 1080 },
]
const LOOKS = [
  ['new-year', 'winter'],
  ['neon', 'neon-club'],
  ['golden', 'golden-hall'],
  ['plain', 'plain'],
] as const

declare global {
  interface Window {
    jsQR(data: Uint8ClampedArray, width: number, height: number): { data: string } | null
  }
}

let bench: Bench | null = null
afterEach(async () => {
  await bench?.close()
  bench = null
})

// What a reader finds in the picture made `scale` of its size, as a far telephone has it: the
// squares run into each other as the browser makes it smaller.
function read(reader: Page, picture: Buffer, scale = 1): Promise<string | null> {
  return reader.evaluate(
    async ({ png, scale }) => {
      const image = new Image()
      image.src = `data:image/png;base64,${png}`
      await image.decode()
      const canvas = document.createElement('canvas')
      canvas.width = Math.round(image.width * scale)
      canvas.height = Math.round(image.height * scale)
      const pen = canvas.getContext('2d') as CanvasRenderingContext2D
      pen.imageSmoothingQuality = 'high'
      pen.drawImage(image, 0, 0, canvas.width, canvas.height)
      const { data } = pen.getImageData(0, 0, canvas.width, canvas.height)
      return window.jsQR(data, canvas.width, canvas.height)?.data ?? null
    },
    { png: picture.toString('base64'), scale },
  )
}

describe('the code of the guests', () => {
  it.each(SIZES)('test_probe_MX_15_code_is_read at $width x $height', async (size) => {
    bench = await Bench.open({ frames: true, silent: true, size })
    const { page } = bench
    const reader = (await page.context().browser()?.newPage()) as Page
    await reader.addScriptTag({ path: 'node_modules/jsqr/dist/jsQR.js' })
    const code = page.locator('.screen-code')
    await bench.tell([], { invite: LINK })
    expect(await code.isVisible()).toBe(false) // it comes with the show
    await bench.start()
    let clock = 1_000_000
    for (const [flies, scene] of LOOKS) {
      await bench.tell([], { invite: LINK, look: { flies, scene, light: 'show' } })
      // the look before gives way in a moment of the show's time
      for (let part = 0; part < 3; part++) {
        await page.evaluate((from) => {
          for (let i = 0; i < 2; i++) window.draw(from + (i * 1000) / 30)
        }, clock)
        clock += 5_000
      }
      const picture = await page.screenshot()
      if (process.env.SCREEN_KEEP) {
        writeFileSync(`${process.env.SCREEN_KEEP}/code-${size.height}-${flies}.png`, picture)
      }
      expect(await read(reader, picture), flies).toBe(LINK)
    }

    const picture = await code.screenshot()
    const box = await code.locator('canvas').boundingBox()
    const squares = await code.locator('canvas').evaluate((canvas) => {
      return (canvas as HTMLCanvasElement).width
    })
    const square = (box?.width ?? 0) / squares
    let least = Infinity
    for (let scale = 1; scale > 0.1; scale -= 0.02) {
      if ((await read(reader, picture, scale)) === LINK) least = square * scale
    }
    console.log(`${size.width}: ${box?.width} px, ${squares} squares, read from ${least} px each`)
    expect(least).toBeLessThan(2.5)

    // its button is not under it, the words are whole, and the end of the party takes it
    const full = await page.locator('.screen-full').boundingBox()
    const place = await code.boundingBox()
    if (full && place) expect(full.x + full.width).toBeLessThanOrEqual(place.x)
    const cut = await code.evaluate((at) => at.scrollHeight - at.clientHeight)
    expect(cut).toBeLessThanOrEqual(0)
    await bench.tell([], { invite: null, state: 'ended' })
    expect(await code.isVisible()).toBe(false)
  })

  // The laptop has the fonts it has: of the two named each is taken where it is, and the
  // letters set apart are wider than those of any.
  it.each(SIZES)('has its words in one line by any font at $width x $height', async (size) => {
    bench = await Bench.open({ webgl: false, silent: true, size })
    const { page } = bench
    await bench.tell([], { invite: LINK })
    await bench.start()
    const code = page.locator('.screen-code')
    await code.waitFor()
    const side = (await code.locator('canvas').boundingBox())?.width
    for (const style of [
      '',
      "font-family: 'DejaVu Sans', Verdana, sans-serif",
      "font-family: 'Liberation Sans Narrow', 'Arial Narrow', sans-serif",
      'letter-spacing: 0.4em',
    ]) {
      const found = await page.evaluate((style) => {
        const root = document.querySelector('.screen') as HTMLElement
        const label = document.querySelector('.screen-code p') as HTMLElement
        const place = document.querySelector('.screen-code') as HTMLElement
        for (const at of [root, label]) {
          const [name, value] = style.split(': ')
          if (name && value) at.style.setProperty(name, value)
        }
        dispatchEvent(new Event('resize'))
        const natural = document.createRange()
        natural.selectNodeContents(label)
        const wide = natural.getBoundingClientRect().width
        const seen = {
          lines: natural.getClientRects().length,
          over: Math.max(wide - place.clientWidth, label.scrollWidth - label.clientWidth),
          below: place.scrollHeight - place.clientHeight,
          size: parseFloat(getComputedStyle(label).fontSize),
        }
        for (const at of [root, label]) {
          at.style.removeProperty('font-family')
          at.style.removeProperty('letter-spacing')
        }
        return seen
      }, style)
      console.log(`${size.width}: ${style || 'as it is'}: ${found.size.toFixed(1)} px`)
      expect(found.lines, style).toBe(1)
      expect(found.over, style).toBeLessThan(1)
      expect(found.below, style).toBeLessThanOrEqual(0)
      expect((await code.locator('canvas').boundingBox())?.width).toBe(side)
    }
  })

  it('is out of the way of midnight, and comes back', async () => {
    bench = await Bench.open({ silent: true })
    const code = bench.page.locator('.screen-code')
    await bench.tell([], { invite: LINK })
    await bench.start()
    await bench.when(() => !document.querySelector('.screen-code')?.hasAttribute('hidden'), 0, 5000)
    expect(await code.isVisible()).toBe(true)
    await bench.rehearse('a')
    await bench.when(() => !!document.querySelector('.screen.midnight'), 0, 20_000)
    expect(await code.isVisible()).toBe(false)
    await bench.when(() => !document.querySelector('.screen.midnight'), 0, 200_000)
    expect(await code.isVisible()).toBe(true)
  })
})
