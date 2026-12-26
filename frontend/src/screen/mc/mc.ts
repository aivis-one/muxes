// The fly that leads the party: its words, its bubble, its voice and its moves together.

import type { Evening } from '../evening'
import type { ScreenEvent } from '../form'
import type { MidnightScene } from '../midnight'
import type { Rect } from '../show/stage/layout.js'
import { createBubble } from './bubble'
import { createBuzz } from './buzz'
import { Host } from './host'
import { readLines, type Lines } from './lines'
import { keep, recall } from './memory'
import type { Phrases } from './phrases'

export interface Mc {
  look(evening: Evening, midnight: MidnightScene): void
  receive(raw: unknown): void // the event `lines`
  arrange(rect: Rect, u: number): void
  close(): void
}

// Till `phrases` come she is silent. `unnamed` stands for the name of a guest that may not be
// shown.
export function createMc(
  root: HTMLElement,
  talk: (on: boolean) => void,
  phrases: Promise<Phrases>,
  unnamed: string,
  send: (event: ScreenEvent) => void,
): Mc {
  const bubble = createBubble(root)
  const buzz = createBuzz()
  let host: Host | null = null
  let written: Lines | null = null // the last that came, till she has her phrases
  void phrases.then((phrases) => {
    const drop = (line: string): void => send({ type: 'unshown', line })
    host = new Host({ phrases, unnamed, memory: recall(), keep, drop, random: Math.random })
    if (written) host.receive(written)
  })
  function hush(): void {
    bubble.hush()
    buzz.hush()
    talk(false)
  }
  return {
    look(evening, midnight) {
      const { way } = evening
      const line = host?.look(performance.now() / 1000, {
        ...evening.season,
        ...midnight.hour,
        quiet: midnight.running,
        heard: evening.heard,
        coming: evening.coming,
      })
      if (line === undefined) return
      hush()
      if (line === null || !way) return
      bubble.say(line.text)
      if (line.id !== null) send({ type: 'shown', line: line.id })
      buzz.say(line.text, way)
      talk(true)
    },
    receive(raw) {
      written = readLines(raw)
      if (written === null) console.warn('lines of an unknown form are passed by')
      else host?.receive(written)
    },
    arrange: (rect, u) => bubble.arrange(rect, u),
    close: () => buzz.hush(),
  }
}
