// What the fly has said, for as long as the tab is there: a page loaded again does not begin
// from the first word. A browser that keeps nothing for the page leaves it the page's own time.

import type { Memory } from './host'

const KEY = 'muxes.said'

export function recall(): Memory {
  try {
    const { used, announced } = JSON.parse(sessionStorage.getItem(KEY) ?? '{}') as Partial<Memory>
    return {
      used: Array.isArray(used) ? used.filter((line) => typeof line === 'string') : [],
      announced: typeof announced === 'string' ? announced : '',
    }
  } catch {
    return { used: [], announced: '' }
  }
}

export function keep(memory: Memory): void {
  try {
    sessionStorage.setItem(KEY, JSON.stringify(memory))
  } catch {
    // full, or closed to the page
  }
}
