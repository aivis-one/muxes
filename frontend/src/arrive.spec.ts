import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { arrive, released } from './arrive'

const PAGE = (script: string) =>
  `<!doctype html><head><script type="module" crossorigin src="/assets/${script}.js"></script></head>`
type Quiet = { happyDOM: { settings: object } }
const lost = () => Promise.reject(new TypeError('Failed to fetch dynamically imported module'))

let served: () => Promise<Response>
beforeEach(() => {
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
  vi.spyOn(Math, 'random').mockReturnValue(1)
  vi.spyOn(console, 'error').mockImplementation(() => {})
  // the script is there to be read, not run
  Object.assign((window as unknown as Quiet).happyDOM.settings, {
    handleDisabledFileLoadingAsSuccess: true,
  })
  document.head.innerHTML = '<script type="module" src="/assets/index-1.js"></script>'
  served = async () => new Response(PAGE('index-1'))
  vi.stubGlobal(
    'fetch',
    vi.fn(() => served()),
  )
})
afterEach(() => {
  document.head.innerHTML = ''
  vi.useRealTimers()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe('a piece of the page', () => {
  it('that does not come is asked for again, later and later', async () => {
    const load = vi.fn<() => Promise<string>>(lost)
    const [waiting, reload] = [vi.fn(), vi.fn()]
    const came = arrive(load, waiting, reload)
    await vi.advanceTimersByTimeAsync(0)
    for (const [i, wait] of [1_000, 2_000, 4_000].entries()) {
      expect(waiting).toHaveBeenCalledTimes(i + 1)
      await vi.advanceTimersByTimeAsync(wait - 1)
      expect(load).toHaveBeenCalledTimes(i + 1)
      if (i === 2) load.mockResolvedValue('here')
      await vi.advanceTimersByTimeAsync(1)
      expect(load).toHaveBeenCalledTimes(i + 2)
    }
    expect(await came).toBe('here')
    expect(reload).not.toHaveBeenCalled()
  })

  it.each([
    ['an error of its own', new Error('own'), 1],
    ['the same error twice', new TypeError('own'), 2],
  ])('that came and fails is told, and left: %s', async (_name, error, times) => {
    const load = vi.fn(() => Promise.reject(error))
    const told = arrive(load, () => {}).catch((why: unknown) => why)
    await vi.advanceTimersByTimeAsync(300_000)
    expect(await told).toBe(error)
    expect(load).toHaveBeenCalledTimes(times)
  })

  it('of a release before: the page is loaded again', async () => {
    served = async () => new Response(PAGE('index-2'))
    const reload = vi.fn()
    void arrive(lost, () => {}, reload)
    await vi.advanceTimersByTimeAsync(999)
    expect(reload).not.toHaveBeenCalled()
    await vi.advanceTimersByTimeAsync(1)
    expect(reload).toHaveBeenCalledOnce()
  })

  it.each<[string, () => Promise<Response>]>([
    ['the same page', async () => new Response(PAGE('index-1'))],
    ['no network', () => Promise.reject(new TypeError('Failed to fetch'))],
    ['a server that is down', async () => new Response(PAGE('index-2'), { status: 502 })],
    ['a page of somebody else', async () => new Response('<html>Wi-Fi</html>')],
  ])('is of this release: %s', async (_name, answer) => {
    served = answer
    expect(await released()).toBe(false)
  })
})
