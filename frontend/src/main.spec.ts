import { afterEach, describe, expect, it, vi } from 'vitest'
import { BUILT_IN } from './texts'

// The page as the browser starts it: src/main.ts against the container's
// /config.json and /texts.json, answered here.
const CONFIG = '{"apiBaseUrl":"https://api.example.com","languages":"ru","defaultLanguage":"ru"}'
const BRAND = '{"ru":{"title":"Muxes"}}'
const SENTENCE = 'Страница не настроена. Попробуйте позже или напишите тому, кто дал вам ссылку.'

interface Page {
  app: HTMLElement
  errors: string[]
}

async function page(
  texts: Response,
  config: () => Response = () => new Response(CONFIG),
): Promise<Page> {
  document.body.innerHTML = '<div id="app"></div>'
  document.title = 'before the page'
  const errors: string[] = []
  vi.spyOn(console, 'error').mockImplementation((message: unknown) => {
    errors.push(String(message))
  })
  vi.stubGlobal(
    'fetch',
    vi.fn(async (path: string) => {
      if (path === '/config.json') {
        return config()
      }
      return path === '/texts.json' ? texts : new Response('', { status: 401 })
    }),
  )
  vi.resetModules()
  await import('./main')
  const app = document.getElementById('app') as HTMLElement
  await vi.waitFor(() => expect(app.querySelector('main')).not.toBeNull())
  return { app, errors }
}

// What the button of the sign-in says, once the API said nobody is in.
async function door(app: HTMLElement): Promise<string | null | undefined> {
  await vi.waitFor(() => expect(app.querySelector('[data-test="sign-in"]')).not.toBeNull())
  return app.querySelector('[data-test="sign-in"]')?.textContent
}

function name(app: HTMLElement): (string | null | undefined)[] {
  return [app.querySelector('[data-test="title"]')?.textContent, document.title]
}

afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe('the name of the page', () => {
  it("test_probe_MX_3_the_page_and_its_tab_have_the_brand's_name", async () => {
    expect(name((await page(new Response(BRAND))).app)).toEqual(['Muxes', 'Muxes'])
    // the pair: no brand -- the container answers {}
    expect(name((await page(new Response('{}'))).app)).toEqual(['Вечеринка', 'Вечеринка'])
  })

  it("is the brand's when the page is not configured, too", async () => {
    const { app } = await page(new Response(BRAND), () => new Response('', { status: 404 }))
    expect(name(app)).toEqual(['Muxes', 'Muxes'])
    expect(app.querySelector('[role="alert"]')?.textContent).toBe(SENTENCE)
  })

  it('is the built-in one when neither file is read, with both reasons said', async () => {
    const { app, errors } = await page(
      new Response('invalid', { status: 500 }),
      () => new Response('', { status: 404 }),
    )
    expect(name(app)).toEqual(['Вечеринка', 'Вечеринка'])
    expect(app.querySelector('[role="alert"]')?.textContent).toBe(SENTENCE)
    expect(errors).toEqual([
      'the page is not configured: ConfigError: /config.json answered 404',
      'texts package not applied, built-in ru texts: /texts.json answered 500',
    ])
  })
})

describe('a page that is not configured', () => {
  it.each([
    ['not 200', () => new Response('x', { status: 502 }), '/config.json answered 502'],
    ['not JSON', () => new Response('<html>'), '/config.json is not JSON'],
    ['no address', () => new Response('{"languages":"ru"}'), '/config.json has no apiBaseUrl'],
    [
      'no answer at all',
      () => {
        throw new TypeError('Failed to fetch')
      },
      'Failed to fetch',
    ],
  ])('test_probe_MX_3_says_a_sentence_and_no_reason: %s', async (_name, config, why) => {
    const { app, errors } = await page(new Response('{}'), config)
    expect(app.querySelector('section')).toBeNull()
    // the whole of what the person reads: the name and the sentence
    expect(app.querySelector('main')?.textContent).toBe(`Вечеринка${SENTENCE}`)
    expect(errors).toHaveLength(1)
    expect(errors[0]).toContain('the page is not configured: ')
    expect(errors[0]).toContain(why)
  })

  it.each([['en'], ['ru,en'], ['en,ru']])(
    'test_probe_MX_3_a_language_not_the_products_is_refused: %s',
    async (languages) => {
      const given = { ...JSON.parse(CONFIG), languages }
      const { app, errors } = await page(
        new Response('{}'),
        () => new Response(JSON.stringify(given)),
      )
      expect(app.querySelector('main')?.textContent).toBe(`Вечеринка${SENTENCE}`)
      expect(errors).toEqual([
        'the page is not configured: ConfigError: en is not a language of the page',
      ])
    },
  )
})

describe('the language of the page', () => {
  it.each([[['ru-RU', 'en']], [['en-US', 'en']], [['de']], [[]]])(
    'is Russian for a browser of %j',
    async (languages) => {
      vi.stubGlobal('navigator', { languages, language: languages[0] ?? '' })
      document.documentElement.lang = ''
      const { app, errors } = await page(new Response('{}'))
      expect(document.documentElement.lang).toBe('ru')
      expect(name(app)).toEqual(['Вечеринка', 'Вечеринка'])
      expect(errors).toEqual([])
    },
  )
})

describe('the page and its texts package', () => {
  it('test_probe_DM_74_broken_texts_json_keeps_page_on_built_in_texts', async () => {
    const { app, errors } = await page(new Response('<html>', { status: 200 }))
    expect(app.querySelector('[data-test="config-error"]')).toBeNull()
    expect(await door(app)).toBe(BUILT_IN.ru?.sign_in)
    expect(app.querySelector('[data-test="title"]')?.textContent).toBe(BUILT_IN.ru?.title)
    expect(errors).toEqual([
      'texts package not applied, built-in ru texts: /texts.json is not JSON',
    ])
  })

  it('keeps the built-in texts when the container refuses the package (500)', async () => {
    const { app, errors } = await page(new Response('invalid', { status: 500 }))
    expect(app.querySelector('[data-test="config-error"]')).toBeNull()
    expect(await door(app)).toBe(BUILT_IN.ru?.sign_in)
    expect(errors).toEqual([
      'texts package not applied, built-in ru texts: /texts.json answered 500',
    ])
  })

  it("takes a valid package's texts, with nothing on the console", async () => {
    const { app, errors } = await page(new Response('{"ru":{"sign_in":"Впустите"}}'))
    expect(await door(app)).toBe('Впустите')
    expect(errors).toEqual([])
  })
})
