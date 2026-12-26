import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { Evening, Heard } from '../evening'
import type { MidnightScene } from '../midnight'
import { createMc, type Mc } from './mc'
import type { ScreenEvent } from '../form'
import type { Phrases } from './phrases'
import { PHRASES } from './standin'

const sounds = vi.hoisted(() => ({ calls: [] as string[] }))
vi.mock('../show/mc/voices.js', () => ({
  VOICE: {},
  speech: (text: string) => [text],
  speak: (_context: unknown, _into: unknown, [text]: string[]) => {
    sounds.calls.push(`speaks ${text}`)
    return { duration: 2, stop: () => sounds.calls.push('stops') }
  },
}))

const gain = {
  cancelScheduledValues: () => {},
  setTargetAtTime: (value: number, at: number) =>
    sounds.calls.push(`music ${value.toFixed(3)} at ${at.toFixed(2)}`),
}
const way = { context: { currentTime: 10 }, music: { gain }, all: {} }

describe('the fly', () => {
  let root: HTMLElement
  let told: boolean[]
  let sent: ScreenEvent[]
  let mc: Mc
  let heard: Heard | null
  let look: () => void
  let midnight: { running: boolean; hour: { midnight: number | null; at: number } }

  let come: (phrases: Phrases) => void

  beforeEach(async () => {
    sessionStorage.clear()
    sounds.calls = []
    told = []
    sent = []
    root = document.createElement('div')
    mc = createMc(
      root,
      (on) => told.push(on),
      new Promise((done) => (come = done)),
      'Гость',
      (event) => sent.push(event),
    )
    mc.arrange({ x: 1, y: 2, w: 300, h: 200 }, 7)
    const season = { winter: false, half: 0 }
    midnight = { running: false, hour: { midnight: null, at: 0 } }
    look = () =>
      mc.look(
        { way, season, heard, coming: [] } as unknown as Evening,
        midnight as unknown as MidnightScene,
      )
    heard = { play: 'a', said: '<img src=x onerror=alert(1)>', guest: null, second: 0, next: null }
    // Till the phrases are there she is silent, and the show goes on.
    look()
    expect([bubble().hidden, told, sounds.calls]).toEqual([true, [], []])
    come(PHRASES)
    await Promise.resolve()
  })

  const bubble = () => root.querySelector('.screen-bubble') as HTMLElement
  const words = () => root.querySelector('.screen-words') as HTMLElement

  it('says a name as text, with its bubble, its voice and its moves', () => {
    expect(bubble().hidden).toBe(true)
    look()
    expect(bubble().hidden).toBe(false)
    expect(bubble().style.width).toBe('300px')
    expect(words().textContent).toContain('«<img src=x onerror=alert(1)>»')
    expect(words().children).toHaveLength(0)
    expect(told.at(-1)).toBe(true)
    // 4 dB down at once, and back when the voice is over
    expect(sounds.calls).toEqual([
      `speaks ${words().textContent}`,
      'music 0.631 at 10.00',
      'music 1.000 at 12.12',
    ])
  })

  it('has the word taken by midnight', () => {
    look()
    midnight.running = true
    look()
    expect([bubble().hidden, told.at(-1), sounds.calls.at(-2)]).toEqual([true, false, 'stops'])
  })

  it('is cut short with the track, and the music is back at once', () => {
    look()
    sounds.calls = []
    heard = null
    look()
    expect([bubble().hidden, words().textContent, told.at(-1)]).toEqual([true, '', false])
    expect(sounds.calls).toEqual(['stops', 'music 1.000 at 10.00'])
    look()
    expect(sounds.calls).toHaveLength(2)
  })

  const LINE = { id: 'n1', play: 'a', section: 'track', edge: 'usual', bold: false, text: 'Ж-ж.' }
  const lines = (...some: object[]) => ({
    ...{ edge: 'usual', bold: 1, of: 3, sober: false, gap: [35, 45] },
    lines: some,
  })

  it('says a line of the server, tells it once, and passes by what is of no form', () => {
    vi.spyOn(console, 'warn').mockImplementation(() => {})
    mc.receive(lines(LINE))
    for (const bad of [null, 5, {}, { ...lines(), gap: [9, 1] }, { ...lines(), bold: 4 }]) {
      mc.receive(bad)
    }
    look()
    expect(words().textContent).toBe('Ж-ж.')
    look()
    mc.receive(lines(LINE, { ...LINE, id: 'n2', play: 'gone' }, { ...LINE, text: 5 }))
    look()
    expect(sent).toEqual([
      { type: 'shown', line: 'n1' },
      { type: 'unshown', line: 'n2' },
    ])
  })
})
