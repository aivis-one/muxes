// The words about the lines a model has written that the server has not answered yet: they are
// kept for as long as the tab is there, for a page that is loaded again must not lose them. By
// one of them a line is in the owner's count, or its place is free.

import type { ScreenEvent } from './form'

export type LineWord = Extract<ScreenEvent, { line: string }>

const KEY = 'muxes.owed.'

export const isLineWord = (word: ScreenEvent): word is LineWord =>
  word.type === 'shown' || word.type === 'unshown'

export function owedOf(party: string): LineWord[] {
  try {
    const kept: unknown = JSON.parse(sessionStorage.getItem(KEY + party) ?? '[]')
    if (!Array.isArray(kept)) return []
    return kept.flatMap((raw: unknown): LineWord[] => {
      const { type, line } = (raw ?? {}) as Partial<LineWord>
      return (type === 'shown' || type === 'unshown') && typeof line === 'string'
        ? [{ type, line }]
        : []
    })
  } catch {
    return []
  }
}

export function owe(party: string, words: ScreenEvent[]): void {
  try {
    sessionStorage.setItem(KEY + party, JSON.stringify(words.filter(isLineWord)))
  } catch {
    // full, or closed to the page
  }
}
