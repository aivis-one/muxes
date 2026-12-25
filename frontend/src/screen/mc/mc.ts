// The fly that leads the party: its words, its bubble, its voice and its moves together.

import type { Evening } from '../evening'
import type { MidnightScene } from '../midnight'
import type { Rect } from '../show/stage/layout.js'
import { createBubble } from './bubble'
import { createBuzz } from './buzz'
import { Host } from './host'
import { keep, recall } from './memory'
import type { Phrases } from './phrases'

export interface Mc {
  look(evening: Evening, midnight: MidnightScene): void
  arrange(rect: Rect, u: number): void
  close(): void
}

// Till `phrases` come she is silent.
export function createMc(
  root: HTMLElement,
  talk: (on: boolean) => void,
  phrases: Promise<Phrases>,
): Mc {
  const bubble = createBubble(root)
  const buzz = createBuzz()
  let host: Host | null = null
  void phrases.then((phrases) => {
    host = new Host({ phrases, memory: recall(), keep, random: Math.random })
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
      })
      if (line === undefined) return
      hush()
      if (line === null || !way) return
      bubble.say(line.text)
      buzz.say(line.text, way)
      talk(true)
    },
    arrange: (rect, u) => bubble.arrange(rect, u),
    close: () => buzz.hush(),
  }
}
