// The texts of the page. They are all in the brand, the texts package of the instance,
// and none is here; this product has their names alone, in ./texts.json: which there
// must be, with the placeholders of each. The same file is in the image, where
// nginx/package.js checks a package by it.
//
// The container serves /texts.json: {<language>: {<key>: text}}. A package that is short
// of a text is refused by its check, but the machine may mount it all the same; then the
// page works, and where the text would be is its name. A package of which nothing can be
// read leaves nothing to show: the page says the one sentence it has of its own
// (./unread.ts) and asks again, by itself, until there is an answer.
//
// The person's language is the first of the browser's languages the instance turns on, by
// its primary subtag; none -- the instance's default. Which languages are on and the
// default come from /config.json (./config, the passport through the env, protocol 5.2.2).
// FALLBACK_LANGUAGE is the page's language when /config.json cannot be read.

import names from './texts.json'

export type Texts = Record<keyof typeof names.keys, string>

export const KEYS = Object.keys(names.keys) as (keyof Texts)[]

// Every language the product has, as primer.yaml declares them.
export const LANGUAGES: readonly string[] = names.languages

export const FALLBACK_LANGUAGE = 'ru'

export class TextsError extends Error {
  constructor(message: string) {
    super(message)
    this.name = 'TextsError'
  }
}

export const TEXTS_PATH = '/texts.json'
const ANSWER_MS = 15_000

export function chooseLanguage(
  preferred: readonly string[],
  enabled: readonly string[],
  fallback: string,
): string {
  for (const tag of preferred) {
    const primary = tag.toLowerCase().split('-')[0] ?? ''
    if (enabled.includes(primary)) {
      return primary
    }
  }
  return fallback
}

const isObject = (raw: unknown): raw is Record<string, unknown> =>
  typeof raw === 'object' && raw !== null && !Array.isArray(raw)

// ``missing`` is told the names of the texts that are not there.
export function parseTexts(
  raw: unknown,
  language: string,
  missing: (keys: string[]) => void = () => {},
): Texts {
  const given = isObject(raw) ? raw[language] : undefined
  if (!isObject(given)) {
    throw new TextsError(`${TEXTS_PATH} has no ${language} texts`)
  }
  const short: string[] = []
  const texts = KEYS.map((key) => {
    const value = Object.hasOwn(given, key) ? given[key] : undefined
    if (typeof value === 'string' && value !== '') {
      return [key, value]
    }
    short.push(key)
    return [key, key]
  })
  if (short.length > 0) {
    missing(short)
  }
  return Object.fromEntries(texts) as Texts
}

export async function loadTexts(
  language: string,
  report: (message: string) => void = (message) => console.error(message),
  fetchFn: typeof fetch = fetch,
): Promise<Texts> {
  const signal = AbortSignal.timeout(ANSWER_MS)
  const response = await fetchFn(TEXTS_PATH, { cache: 'no-store', signal })
  if (!response.ok) {
    throw new TextsError(`${TEXTS_PATH} answered ${response.status}`)
  }
  let body: unknown
  try {
    body = await response.json()
  } catch {
    throw new TextsError(`${TEXTS_PATH} is not JSON`)
  }
  return parseTexts(body, language, (keys) =>
    report(`the brand has no ${language} text for: ${keys.join(', ')}`),
  )
}
