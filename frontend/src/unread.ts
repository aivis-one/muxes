// The one sentence that is the product's own: the texts of the brand are not read, and there
// is nothing else to say it with. ci/check_words.py lets a word a person reads into this
// file and no other, and one string of it for a language.

import { FALLBACK_LANGUAGE } from './texts'

const SENTENCE: Record<string, string> = {
  ru: 'Страница пока не открывается. Пробуем снова, обновлять не нужно.',
}

export function sayUnread(at: HTMLElement, language: string): void {
  const line = document.createElement('p')
  line.setAttribute('role', 'alert')
  line.dataset.test = 'unread'
  line.textContent = SENTENCE[language] ?? SENTENCE[FALLBACK_LANGUAGE] ?? ''
  const place = document.createElement('main')
  place.className = 'unread'
  place.append(line)
  at.replaceChildren(place)
}

const FIRST_MS = 1_000
const MOST_MS = 60_000

// How long to wait before the next try: twice as long each time, up to a minute, and by
// chance a half less, so that all the pages do not come at once when the server is back.
export function waitOf(tries: number, chance: () => number = Math.random): number {
  return Math.min(FIRST_MS * 2 ** tries, MOST_MS) * (0.5 + chance() / 2)
}
