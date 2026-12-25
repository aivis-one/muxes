import { writeFileSync } from 'node:fs'
import { afterEach, describe, expect, it } from 'vitest'
import { Bench } from './bench'

const LOOKS = [
  ['new-year', 'winter'],
  ['neon', 'neon-club'],
  ['golden', 'golden-hall'],
  ['plain', 'plain'],
] as const

const SMALL = { width: 320, height: 180 }

let bench: Bench
afterEach(() => bench.close())

// The canvas after so many frames from here, thirty a second.
let clock = 1_000_000
async function drawn(frames: number): Promise<string> {
  const from = clock
  clock += frames * 1000
  return bench.page.evaluate(
    ({ from, frames }) => {
      for (let i = 0; i < frames; i++) window.draw(from + (i * 1000) / 30)
      return (document.querySelector('.screen > canvas') as HTMLCanvasElement).toDataURL()
    },
    { from, frames },
  )
}

// whether the donor's picture is the same is for eyes: the pairs are beside the report
describe('the picture', () => {
  it('test_probe_MX_11_four_looks_as_the_donor', async () => {
    bench = await Bench.open({ frames: true, size: SMALL })
    expect(await bench.page.isVisible('.screen-no-picture')).toBe(false)
    const pictures: string[] = []
    for (const [flies, scene] of LOOKS) {
      await bench.tell([], { look: { flies, scene, light: 'show' } })
      const picture = await drawn(8)
      pictures.push(picture)
      if (process.env.SCREEN_KEEP) {
        const file = Buffer.from(picture.split(',')[1] as string, 'base64')
        writeFileSync(`${process.env.SCREEN_KEEP}/look-${flies}.png`, file)
      }
      expect(picture.length).toBeGreaterThan(30_000) // a picture, not one colour
    }
    expect(new Set(pictures).size).toBe(4)

    // a name the show does not have changes nothing, and the rest of the look is put on
    const twice = async (look: { flies: string; scene: string; light: string }) => {
      const other = await Bench.open({ frames: true, size: SMALL })
      const kept = bench
      bench = other
      await bench.tell([], { look: { flies: 'plain', scene: 'plain', light: 'show' } })
      await bench.tell([], { look })
      clock = 1_000_000
      const picture = await drawn(5)
      await other.close()
      bench = kept
      return picture
    }
    const known = await twice({ flies: 'neon', scene: 'plain', light: 'show' })
    const strange = await twice({ flies: 'neon', scene: 'toString', light: 'strobe' })
    expect(strange).toBe(known)
  })

  it('comes back when the graphics were lost', async () => {
    bench = await Bench.open({ frames: true, size: SMALL })
    await drawn(3)
    const back = await bench.page.evaluate(async () => {
      const canvas = document.querySelector('.screen > canvas') as HTMLCanvasElement
      const lose = canvas.getContext('webgl2')?.getExtension('WEBGL_lose_context')
      const once = (name: string) => new Promise((done) => canvas.addEventListener(name, done))
      const [lost, restored] = [once('webglcontextlost'), once('webglcontextrestored')]
      lose?.loseContext()
      await lost
      await new Promise((done) => setTimeout(done, 50))
      lose?.restoreContext()
      await restored
      return true
    })
    expect(back).toBe(true)
    expect((await drawn(5)).length).toBeGreaterThan(30_000)
    expect(bench.console.join('\n')).not.toContain('uncaught')
  })
})
