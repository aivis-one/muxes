// What the fly has said, for as long as the tab is there: a page loaded again does not begin
// from the first word. A browser that keeps nothing for the page leaves it the page's own time.

import type { Memory } from './host'

const KEY = 'muxes.said'

export function recall(): Memory {
  try {
    const kept = JSON.parse(sessionStorage.getItem(KEY) ?? '{}') as Partial<Memory>
    const texts = (raw: unknown): string[] =>
      Array.isArray(raw) ? raw.filter((each) => typeof each === 'string') : []
    const { announced } = kept
    return {
      used: texts(kept.used),
      done: texts(kept.done),
      announced: typeof announced === 'string' ? announced : '',
    }
  } catch {
    return { used: [], done: [], announced: '' }
  }
}

export function keep(memory: Memory): void {
  try {
    sessionStorage.setItem(KEY, JSON.stringify(memory))
  } catch {
    // full, or closed to the page
  }
}
