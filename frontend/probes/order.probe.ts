// The name of the guest whose track sounds: on the screen beside "now playing", and in the
// words of the fly. Whatever the name is, it is text, and it stays in its place.

import { writeFileSync } from 'node:fs'
import { afterEach, describe, expect, it } from 'vitest'
import { Bench, texts } from './bench'
import { noise } from './tones'

const NAMES = [
  ['Анна', 'Анна'],
  ['', texts.guest_unnamed], // the name may not be shown
  ['Щ'.repeat(20), 'Щ'.repeat(20)],
  ['<img/onerror=x>', '<img/onerror=x>'],
  ['{track}$&', '{track}$&'],
  ['W'.repeat(20), 'W'.repeat(20)],
] as const
const SIZES = [
  { width: 1280, height: 720 },
  { width: 1920, height: 1080 },
  { width: 768, height: 1024 },
]

let bench: Bench | null = null
afterEach(async () => {
  await bench?.close()
  bench = null
})

describe('the name of the one who asked', () => {
  it.each(SIZES)('test_probe_MX_16_the_name_on_the_screen at $width x $height', async (size) => {
    for (const [guest, shown] of NAMES) {
      bench = await Bench.open({ size, webgl: false })
      const sound = { body: noise({ seconds: 30, db: -30, seed: 3 }) }
      const asked = bench.entry('asked', sound, { to: 30, guest })
      const own = bench.entry('own', sound, { to: 30 })
      await bench.tell([asked, own])
      await bench.start()
      await bench.until({ type: 'started', play: asked.play })
      await bench.pause(700)
      expect(await bench.text('order')).toContain(shown)
      expect(await bench.text('words')).toContain(shown)
      const [order, box, images, end] = await bench.page.evaluate(() => {
        const at = (name: string) => {
          const range = document.createRange()
          range.selectNodeContents(document.querySelector(name) as HTMLElement)
          return range.getBoundingClientRect().toJSON() as DOMRect
        }
        const found = document.querySelectorAll('.screen img').length
        const now = document.querySelector('.screen-now') as HTMLElement
        const box = now.getBoundingClientRect().toJSON() as DOMRect
        return [at('.screen-order'), box, found, at('.screen-next').bottom] as const
      })
      expect(images).toBe(0)
      expect(order.left).toBeGreaterThan(box.left)
      // the widest there can be are cut by the panel, as a long title is
      if (!/^[ЩW]+$/.test(guest)) expect(order.right).toBeLessThanOrEqual(box.right)
      expect(end).toBeLessThan(box.bottom) // and the next one has its line still
      if (process.env.SCREEN_KEEP && guest === 'Анна') {
        const file = `${process.env.SCREEN_KEEP}/order-${size.width}.png`
        writeFileSync(file, await bench.page.screenshot())
      }
      if (guest === 'Анна') {
        await bench.skip(asked.play)
        await bench.until({ type: 'started', play: own.play })
        // with the title of the track, when the one has given way to the other
        await bench.when(
          () => document.querySelector('.screen-order')?.textContent === '',
          null,
          30_000,
        )
        expect(await bench.text('current')).toContain('own')
      }
      expect(bench.console.filter((line) => line.startsWith('uncaught'))).toEqual([])
      await bench.close()
      bench = null
    }
  })
})
