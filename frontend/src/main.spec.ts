import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { RU } from './standin'
import { waitOf } from './unread'

// The page as the browser starts it: src/main.ts against the container's
// /config.json and /texts.json, answered here.
const CONFIG = '{"apiBaseUrl":"https://api.example.com","languages":"ru","defaultLanguage":"ru"}'
const BRAND = JSON.stringify({ ru: { ...RU, title: 'Muxes' } })

interface Page {
  app: HTMLElement
  errors: string[]
}

async function page(
  texts: Response | (() => Response),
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
      return path === '/texts.json'
        ? typeof texts === 'function'
          ? texts()
          : texts
        : new Response('', { status: 401 })
    }),
  )
  vi.resetModules()
  await import('./main')
  const app = document.getElementById('app') as HTMLElement
  await vi.waitFor(() => expect(app.querySelector('main, .screen-page')).not.toBeNull())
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
  vi.useRealTimers()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

const NOT_READ = /^the texts of the brand are not read: /
const sentence = (app: HTMLElement) => app.querySelector('[data-test="unread"]')

describe('the name of the page', () => {
  it("test_probe_MX_3_the_page_and_its_tab_have_the_brand's_name", async () => {
    expect(name((await page(new Response(BRAND))).app)).toEqual(['Muxes', 'Muxes'])
  })

  it("is the brand's when the page is not configured, too", async () => {
    const { app } = await page(new Response(BRAND), () => new Response('', { status: 404 }))
    expect(name(app)).toEqual(['Muxes', 'Muxes'])
    expect(app.querySelector('[role="alert"]')?.textContent).toBe('config_error')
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
    const { app, errors } = await page(new Response(BRAND), config)
    expect(app.querySelector('section')).toBeNull()
    // the whole of what the person reads: the name and the sentence
    expect(app.querySelector('main')?.textContent).toBe('Muxesconfig_error')
    expect(errors).toHaveLength(1)
    expect(errors[0]).toContain('the page is not configured: ')
    expect(errors[0]).toContain(why)
  })

  it.each([['en'], ['ru,en'], ['en,ru']])(
    'test_probe_MX_3_a_language_not_the_products_is_refused: %s',
    async (languages) => {
      const given = { ...JSON.parse(CONFIG), languages }
      const { app, errors } = await page(
        new Response(BRAND),
        () => new Response(JSON.stringify(given)),
      )
      expect(app.querySelector('main')?.textContent).toBe('Muxesconfig_error')
      expect(errors).toEqual([
        'the page is not configured: ConfigError: en is not a language of the page',
      ])
    },
  )
})

// MX-26: nobody stands by the screen of a party to load it again.
describe('the screen of a party', () => {
  const opened = vi.fn(async (at: HTMLElement) => {
    at.innerHTML = '<div class="screen-page"></div>'
  })
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    vi.spyOn(Math, 'random').mockReturnValue(1)
    window.history.replaceState(null, '', '/screen/x#pass')
    opened.mockClear()
    vi.doMock('./screen/page', () => ({ openScreen: opened }))
  })
  afterEach(() => {
    vi.doUnmock('./screen/page')
    window.history.replaceState(null, '', '/')
  })
  const no = () => new Response('no', { status: 502 })
  const here = () => window.location.pathname + window.location.hash

  it.each([
    ['the configuration', no, () => new Response(BRAND)],
    ['the texts', () => new Response(CONFIG), no],
    ['both', no, no],
  ])('waits for %s, and opens by itself', async (_name, config, brand) => {
    let [settings, words] = [config, brand]
    const { app } = await page(
      () => words(),
      () => settings(),
    )
    expect(sentence(app)).not.toBeNull()
    await vi.advanceTimersByTimeAsync(1_000)
    expect([opened.mock.calls.length, sentence(app) === null]).toEqual([0, false])
    ;[settings, words] = [() => new Response(CONFIG), () => new Response(BRAND)]
    await vi.advanceTimersByTimeAsync(1_000) // two seconds is the second wait
    expect(opened).not.toHaveBeenCalled()
    await vi.advanceTimersByTimeAsync(1_000)
    await vi.waitFor(() => expect(opened).toHaveBeenCalledOnce())
    expect([app.querySelector('.screen-page') === null, here()]).toEqual([false, '/screen/x#pass'])
  })

  it('whose file does not come at first says so, and opens when it comes', async () => {
    const real = await vi.importActual<typeof import('./arrive')>('./arrive')
    const load = vi.fn<() => Promise<never>>().mockRejectedValueOnce(new TypeError('no file'))
    vi.doMock('./arrive', () => ({
      arrive: (file: () => Promise<unknown>, waiting: () => void) =>
        real.arrive(() => (load.mock.calls.length > 0 ? file() : load()), waiting),
    }))
    const { app } = await page(new Response(BRAND))
    vi.doUnmock('./arrive')
    expect([sentence(app) === null, opened.mock.calls.length]).toEqual([false, 0])
    await vi.advanceTimersByTimeAsync(1_000)
    await vi.waitFor(() => expect(opened).toHaveBeenCalledOnce())
    expect(here()).toBe('/screen/x#pass')
  })

  it('that fails by itself is not opened again and again', async () => {
    const left = new Promise((done) => process.once('unhandledRejection', done))
    opened.mockImplementationOnce(async (at) => {
      at.innerHTML = '<div class="screen-page"></div>'
      throw new TypeError('of the screen itself')
    })
    await page(new Response(BRAND))
    expect(String(await left)).toContain('of the screen itself')
    await vi.advanceTimersByTimeAsync(300_000)
    expect(opened).toHaveBeenCalledOnce()
  })
})

describe('the language of the page', () => {
  it.each([[['ru-RU', 'en']], [['en-US', 'en']], [['de']], [[]]])(
    'is Russian for a browser of %j',
    async (languages) => {
      vi.stubGlobal('navigator', { languages, language: languages[0] ?? '' })
      document.documentElement.lang = ''
      const { app, errors } = await page(new Response(BRAND))
      expect(document.documentElement.lang).toBe('ru')
      expect(name(app)).toEqual(['Muxes', 'Muxes'])
      expect(errors).toEqual([])
    },
  )
})

// Changed by MX-20: the page had texts of its own to go on with.
describe('the page and the texts of the brand', () => {
  it.each([
    ['there is none', () => new Response('no', { status: 500 }), 'answered 500'],
    ['it is not JSON', () => new Response('{'), 'is not JSON'],
    ['it is of another language', () => new Response('{"en":{}}'), 'has no ru texts'],
  ])('test_probe_MX_20_the_brand_is_gone_and_back: %s', async (_name, bad, why) => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    vi.spyOn(Math, 'random').mockReturnValue(1)
    let brand = bad
    const { app, errors } = await page(() => brand())
    const asked = (): number =>
      vi.mocked(fetch).mock.calls.filter(([path]) => path === '/texts.json').length
    expect(sentence(app)?.getAttribute('role')).toBe('alert')
    expect(app.textContent).toBe(sentence(app)?.textContent)
    expect(app.textContent?.length).toBeGreaterThan(20)
    expect(errors).toHaveLength(1)
    expect(errors[0]).toMatch(NOT_READ)
    expect(errors[0]).toContain(why)
    await vi.advanceTimersByTimeAsync(3_000) // after a second, and after two more
    expect(asked()).toBe(3)
    await vi.advanceTimersByTimeAsync(3_800)
    expect(asked()).toBe(3)
    brand = () => new Response(BRAND)
    await vi.advanceTimersByTimeAsync(200)
    vi.useRealTimers()
    expect(await door(app)).toBe('sign_in')
    expect([sentence(app), name(app)]).toEqual([null, ['Muxes', 'Muxes']])
    expect(asked()).toBe(4)
  })

  it('has the name of a text where the brand has none, and says so on the console', async () => {
    const { app, errors } = await page(new Response('{"ru":{"title":"Muxes","sign_in":""}}'))
    expect(await door(app)).toBe('sign_in')
    expect(name(app)).toEqual(['Muxes', 'Muxes'])
    expect(errors).toHaveLength(1)
    expect(errors[0]).toContain('the brand has no ru text for: config_error, ')
  })

  it('test_probe_MX_20_markup_is_text', async () => {
    const mark = '<img src=x onerror=alert(1)>'
    const given = JSON.stringify({ ru: { ...RU, title: mark, sign_in: mark } })
    const { app } = await page(new Response(given))
    expect(await door(app)).toBe(mark)
    expect(name(app)).toEqual([mark, mark])
    expect(app.querySelector('img')).toBeNull()
  })
})

describe('the wait between two tries', () => {
  it('grows to a minute, and no two pages have the same one', () => {
    const most = [0, 1, 2, 5, 6, 7, 40].map((tries) => waitOf(tries, () => 1))
    expect(most).toEqual([1_000, 2_000, 4_000, 32_000, 60_000, 60_000, 60_000])
    expect(waitOf(40, () => 0)).toBe(30_000)
    expect(new Set([1, 2, 3, 4].map(() => waitOf(5))).size).toBeGreaterThan(1)
  })
})
