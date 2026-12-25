// The way of the phrases from the server to the fly. Only the form of the answer is looked at.
//
// It is of the page and not of the screen: what both would take is cut by the build into a file
// of its own, and the screen is one (vite.config.ts).

import { waitOf } from '../../unread'
import type { Phrase, Phrases } from './phrases'

export const PHRASES_PATH = '/phrases.json'
const ANSWER_MS = 15_000
const SECTIONS: readonly unknown[] = [
  'track',
  'order',
  'between',
  'near',
  'after',
] satisfies Phrase['section'][]

type Fields = Record<string, unknown>
const isFields = (raw: unknown): raw is Fields => typeof raw === 'object' && raw !== null
const isPhrase = (raw: unknown): raw is Phrase =>
  isFields(raw) &&
  SECTIONS.includes(raw.section) &&
  typeof raw.line === 'string' &&
  [raw.bold, raw.winter, raw.drink, raw.spare].every((each) => typeof each === 'boolean')

export function isPhrases(raw: unknown): raw is Phrases {
  return (
    isFields(raw) &&
    typeof raw.untitled === 'string' &&
    Array.isArray(raw.all) &&
    raw.all.every(isPhrase)
  )
}

// Asked for until they are there, more and more seldom: the laptop by the loudspeakers has
// nobody to load its page again.
export async function loadPhrases(language: string): Promise<Phrases> {
  for (let tries = 0; ; tries += 1) {
    try {
      const signal = AbortSignal.timeout(ANSWER_MS)
      const answer = await fetch(PHRASES_PATH, { cache: 'no-store', signal })
      const body: unknown = answer.ok ? await answer.json() : null
      const phrases = isFields(body) ? body[language] : null
      if (isPhrases(phrases)) return phrases
      console.warn(`the fly has no phrases: ${answer.status}`)
    } catch {
      console.warn('the fly has no phrases: no answer')
    }
    await new Promise((done) => setTimeout(done, waitOf(tries)))
  }
}
