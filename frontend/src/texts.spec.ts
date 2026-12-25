import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it, vi } from 'vitest'
import {
  FALLBACK_LANGUAGE,
  KEYS,
  LANGUAGES,
  TEXTS_PATH,
  TextsError,
  chooseLanguage,
  loadTexts,
  parseTexts,
} from './texts'

const answer = (status: number, body: string) =>
  vi.fn(async () => new Response(body, { status })) as unknown as typeof fetch
const WHOLE = Object.fromEntries(KEYS.map((key) => [key, `the ${key}`]))

describe('the languages of the product', () => {
  // The machine checks an instance's languages against primer.yaml, the page and the check
  // of a package against texts.json.
  it('are those that primer.yaml declares', () => {
    // vitest runs in frontend/, the package's root (vitest.config.ts)
    const file = join(process.cwd(), '..', 'primer.yaml')
    const line = readFileSync(file, 'utf-8')
      .split('\n')
      .find((text) => text.startsWith('languages:'))
    const declared = (line ?? '').replace(/#.*$/, '').match(/\[(.*)\]/)?.[1] ?? ''
    expect(declared.split(',').map((code) => code.trim())).toEqual(LANGUAGES)
    expect(LANGUAGES).toContain(FALLBACK_LANGUAGE)
  })
})

describe('chooseLanguage', () => {
  // the person's language: the first of the browser's the instance turns on,
  // by its primary subtag; none -- the instance's default
  it.each([
    [['ru-RU', 'en'], ['en', 'ru'], 'en', 'ru'],
    [['de', 'RU'], ['en', 'ru'], 'en', 'ru'],
    [['en-GB', 'ru'], ['en', 'ru'], 'ru', 'en'],
    [['de', 'fr'], ['en', 'ru'], 'ru', 'ru'],
    [[], ['en', 'ru'], 'ru', 'ru'],
    // a language of the product the instance does not turn on is not taken
    [['ru-RU', 'en'], ['en'], 'en', 'en'],
    [['ru'], ['en'], 'en', 'en'],
    // the first turned on wins, in the browser's order, not the instance's
    [['en', 'ru'], ['ru', 'en'], 'ru', 'en'],
  ])('%j of %j, default %s -> %s', (preferred, enabled, fallback, language) => {
    expect(chooseLanguage(preferred, enabled, fallback)).toBe(language)
  })
})

describe('parseTexts', () => {
  it("takes the brand's texts of the language, and passes by what it does not know", () => {
    const missing = vi.fn()
    const raw = { ru: { ...WHOLE, of_tomorrow: 'x' }, en: { title: 'E' } }
    expect(parseTexts(raw, 'ru', missing)).toEqual(WHOLE)
    expect(missing).not.toHaveBeenCalled()
  })

  it.each([undefined, '', 1, null])('has the name of a text that is %j', (value) => {
    const missing = vi.fn()
    const texts = parseTexts({ ru: { ...WHOLE, retry: value } }, 'ru', missing)
    expect(texts).toEqual({ ...WHOLE, retry: 'retry' })
    expect(missing).toHaveBeenCalledExactlyOnceWith(['retry'])
  })

  it.each([null, [], 'x', {}, { en: WHOLE }, { ru: [] }, { ru: null }])(
    'refuses %j: there is nothing to show',
    (raw) => {
      expect(() => parseTexts(raw, 'ru')).toThrow(TextsError)
    },
  )
})

describe('loadTexts', () => {
  it(`reads ${TEXTS_PATH} without the cache, and not for ever`, async () => {
    const fetchFn = answer(200, JSON.stringify({ ru: WHOLE }))
    expect(await loadTexts('ru', vi.fn(), fetchFn)).toEqual(WHOLE)
    const [path, given] = vi.mocked(fetchFn).mock.calls[0] ?? []
    expect([path, given?.cache]).toEqual([TEXTS_PATH, 'no-store'])
    expect(given?.signal).toBeInstanceOf(AbortSignal)
  })

  it('names each text that is missing', async () => {
    const report = vi.fn()
    await loadTexts('ru', report, answer(200, '{"ru":{"title":"T"}}'))
    const said = String(report.mock.calls[0]?.[0])
    expect(said).toMatch(/^the brand has no ru text for: /)
    expect(said.replace(/^.*: /, '').split(', ')).toEqual(KEYS.filter((key) => key !== 'title'))
  })

  it('refuses an answer that is not 200 or not JSON', async () => {
    await expect(loadTexts('ru', vi.fn(), answer(500, 'x'))).rejects.toThrow('answered 500')
    await expect(loadTexts('ru', vi.fn(), answer(200, '<html>'))).rejects.toThrow('is not JSON')
  })
})
