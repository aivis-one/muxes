import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Source } from './form'
import type { ServerHooks } from './server'
import { RU as TEXTS } from '../standin'

const API = 'https://api.example.com'
const PARTY = '11111111-1111-4111-8111-111111111111'
const PASS = 'an-invented-pass'

const stand = vi.hoisted(() => ({
  sources: [] as { party: string; hooks: ServerHooks }[],
  mounted: [] as { source: unknown; gone: boolean }[],
}))
vi.mock('./server', () => ({
  WAITS_MS: [1000, 2000],
  ServerSource: class {
    constructor(_api: string, party: string, hooks: ServerHooks) {
      stand.sources.push({ party, hooks })
    }
  },
}))
vi.mock('./screen', () => ({
  dress: () => () => {},
  mountScreen: (at: HTMLElement, source: Source) => {
    const mounted = { source, gone: false }
    stand.mounted.push(mounted)
    const place = document.createElement('div')
    place.className = 'screen'
    at.append(place)
    return { unmount: () => ((mounted.gone = true), place.remove()) }
  },
}))
const { openScreen } = await import('./page')

let at: HTMLElement
let answers: (() => Response)[]
let asked: [string, RequestInit][]
let phrases: number

const says =
  (status: number, body: unknown = {}) =>
  () =>
    new Response(JSON.stringify(body), { status })
const open = async (address: string): Promise<void> => {
  history.replaceState(null, '', address)
  void openScreen(at, API, TEXTS, 'ru')
  await vi.advanceTimersByTimeAsync(0)
}
const text = (): string => at.textContent ?? ''

beforeEach(() => {
  vi.useFakeTimers()
  vi.spyOn(console, 'warn').mockImplementation(() => {})
  Object.defineProperty(window, 'opener', { value: {}, writable: true, configurable: true })
  stand.sources.length = stand.mounted.length = 0
  document.body.innerHTML = '<div id="app"></div>'
  at = document.getElementById('app') as HTMLElement
  answers = []
  asked = []
  phrases = 0
  vi.stubGlobal('fetch', async (url: string, init: RequestInit) => {
    if (url === '/phrases.json') {
      phrases += 1
      return new Response('no', { status: 500 }) // and the screen is there all the same
    }
    asked.push([url, init])
    const answer = answers.shift()
    if (!answer) throw new TypeError('Failed to fetch')
    return answer()
  })
})
afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
  history.replaceState(null, '', '/')
})

describe('the address of the screen', () => {
  it('changes the pass for a cookie and takes it out of the address', async () => {
    answers = [says(200, { party: PARTY })]
    await open(`/screen#${PASS}`)
    const [[url, init]] = asked as [[string, RequestInit]]
    expect([init.method, url, init.body]).toEqual([
      'POST',
      `${API}/api/v1/screens/enter`,
      JSON.stringify({ token: PASS }),
    ])
    expect(init.credentials).toBe('include')
    expect(location.pathname + location.hash).toBe(`/screen/${PARTY}`)
    expect(stand.sources.map(({ party }) => party)).toEqual([PARTY])
    expect(at.querySelectorAll('.screen')).toHaveLength(1)
    expect(document.documentElement.outerHTML).not.toContain(PASS)
    expect(window.opener).toBeNull()
  })

  it('goes on by the cookie when it is loaded again', async () => {
    await open(`/screen/${PARTY}`)
    expect([asked, phrases]).toEqual([[], 1])
    expect(stand.sources.map(({ party }) => party)).toEqual([PARTY])
  })

  it('keeps the pass until there is an answer', async () => {
    answers = [
      () => {
        throw new TypeError('Failed to fetch')
      },
      says(503),
      says(200, { party: 'no party' }),
      says(200, { party: PARTY }),
    ]
    await open(`/screen#${PASS}`)
    expect(text()).toBe(TEXTS.screen_network)
    expect(location.hash).toBe(`#${PASS}`)
    await vi.advanceTimersByTimeAsync(10_000)
    expect(location.pathname).toBe(`/screen/${PARTY}`)
    expect(vi.mocked(console.warn).mock.calls.flat().join()).not.toContain(PASS)
  })

  it.each(['/screen', '/screen/', '/screen/x', `/screen/${PARTY}/x`])(
    'says that the link is no good at %s',
    async (address) => {
      await open(address)
      expect(text()).toBe(TEXTS.screen_gone)
      expect([asked, stand.mounted]).toEqual([[], []])
    },
  )

  it('says so of a pass that opens nothing, and asks no more', async () => {
    answers = [says(404)]
    await open(`/screen#${PASS}`)
    await vi.advanceTimersByTimeAsync(60_000)
    expect(text()).toBe(TEXTS.screen_gone)
    expect(at.querySelector('button')).toBeNull()
    expect(asked).toHaveLength(1)
    expect(location.pathname + location.hash).toBe('/screen')
  })
})

describe('the end of a show', () => {
  it.each([
    ['revoked', TEXTS.screen_revoked],
    ['deleted', TEXTS.screen_deleted],
    ['closed', TEXTS.music_gone],
    ['gone', TEXTS.screen_gone],
  ] as const)('is told in words: %s', async (why, words) => {
    await open(`/screen/${PARTY}`)
    stand.sources[0]?.hooks.over(why)
    expect(stand.mounted[0]?.gone).toBe(true) // and the sound with it
    expect(text()).toBe(words)
    expect(at.querySelector('button')).toBeNull()
  })

  it('at another screen may be taken back here', async () => {
    await open(`/screen/${PARTY}`)
    stand.sources[0]?.hooks.over('elsewhere')
    expect(stand.mounted[0]?.gone).toBe(true)
    expect(text()).toBe(`${TEXTS.screen_elsewhere}${TEXTS.screen_here}`)
    at.querySelector('button')?.click()
    expect(stand.mounted.map(({ gone }) => gone)).toEqual([true, false])
    expect(at.querySelector('.screen-page')).toBeNull()
  })

  it('is not at a crowd: the words stand over the show', async () => {
    await open(`/screen/${PARTY}`)
    const line = at.querySelector('.screen-crowded') as HTMLElement
    expect(line.hidden).toBe(true)
    stand.sources[0]?.hooks.crowded(true)
    expect([line.hidden, line.textContent]).toEqual([false, TEXTS.screen_crowded])
    stand.sources[0]?.hooks.crowded(false)
    expect(line.hidden).toBe(true)
    expect(stand.mounted[0]?.gone).toBe(false)
  })
})
