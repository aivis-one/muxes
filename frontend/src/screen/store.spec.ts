import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { RETRY_MS, STALLED_MS, TrackStore, type Wanted } from './store'

const told: string[] = []
const hooks = {
  brought: () => void told.push('brought'),
  failed: ({ file }: Wanted, why: string) => void told.push(`${file} ${why}`),
}
const want = (...files: string[]): Wanted[] =>
  files.map((file) => ({ file, link: `https://files.example.com/${file}` }))
const fetched = vi.fn<(link: string, init: RequestInit) => Promise<Response>>()
const asked = (): string[] => fetched.mock.calls.map(([link]) => link.split('/').pop() as string)

const live = new Set<string>()
let store: TrackStore

beforeEach(() => {
  vi.useFakeTimers()
  vi.stubGlobal('fetch', fetched)
  fetched.mockImplementation(async () => new Response('sound'))
  let count = 0
  vi.spyOn(URL, 'createObjectURL').mockImplementation(() => {
    live.add(`blob:${++count}`)
    return `blob:${count}`
  })
  vi.spyOn(URL, 'revokeObjectURL').mockImplementation((address) => void live.delete(address))
  told.length = 0
  live.clear()
  store = new TrackStore(hooks)
})
afterEach(() => {
  store.close()
  vi.useRealTimers()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
  fetched.mockReset()
})

const settle = () => vi.advanceTimersByTimeAsync(0)

describe('the store of tracks', () => {
  it('brings one at a time, the nearest first, the same track once', async () => {
    let open = (): void => {}
    fetched.mockImplementationOnce(
      () => new Promise((done) => (open = () => done(new Response('sound')))),
    )
    store.want(want('a', 'b', 'a'), [])
    await settle()
    expect(asked()).toEqual(['a'])
    open()
    await vi.waitFor(() => expect(told).toEqual(['brought', 'brought']))
    expect(asked()).toEqual(['a', 'b'])
    expect(live.size).toBe(2)
  })

  it('lets go what is wanted no more, but not what sounds', async () => {
    store.want(want('a', 'b'), [])
    await vi.waitFor(() => expect(live.size).toBe(2))
    store.want(want('b'), ['a'])
    expect(live.size).toBe(2)
    store.want(want('b'), [])
    expect(live.size).toBe(1)
    expect(store.address('a')).toBeNull()
    expect(store.address('b')).not.toBeNull()
  })

  it('leaves a download nobody wants any more', async () => {
    fetched.mockImplementationOnce(() => new Promise(() => {}))
    store.want(want('a'), [])
    store.want(want('b'), [])
    await vi.waitFor(() => expect(told).toEqual(['brought']))
    expect(fetched.mock.calls[0]?.[1].signal?.aborted).toBe(true)
  })

  it.each([
    [400, 'link'],
    [403, 'link'],
    [404, 'file'],
    [410, 'file'],
    [429, 'network'],
    [500, 'network'],
    [502, 'network'],
  ])('tells %i as "%s"', async (status, why) => {
    fetched.mockImplementation(async () => new Response('no', { status }))
    store.want(want('a'), [])
    await settle()
    store.want([], [])
    expect(told[0]).toBe(`a ${why}`)
  })

  it('tries again later and later, and at once when the network is back', async () => {
    fetched.mockRejectedValue(new TypeError('Failed to fetch'))
    store.want(want('a'), [])
    await settle()
    expect(store.cutOff).toBe(true)
    for (const [i, wait] of [...RETRY_MS, 30_000].entries()) {
      await vi.advanceTimersByTimeAsync(wait - 1)
      expect(asked()).toHaveLength(i + 1)
      await vi.advanceTimersByTimeAsync(1)
      expect(asked()).toHaveLength(i + 2)
    }
    fetched.mockImplementation(async () => new Response('sound'))
    store.again()
    await vi.waitFor(() => expect(store.address('a')).not.toBeNull())
    expect(store.cutOff).toBe(false)
  })

  it('waits for a new link in place of one that is out of time', async () => {
    fetched.mockImplementationOnce(async () => new Response('no', { status: 403 }))
    store.want(want('a'), [])
    await settle()
    store.want(want('a'), [])
    await vi.advanceTimersByTimeAsync(60_000)
    expect(asked()).toEqual(['a'])
    store.want([{ file: 'a', link: 'https://files.example.com/new' }], [])
    await vi.waitFor(() => expect(store.address('a')).not.toBeNull())
  })

  it('MX-26: a refused link is no lost network, and a lost network is still seen', async () => {
    fetched.mockRejectedValueOnce(new TypeError('Failed to fetch'))
    fetched.mockImplementation(async (link) => {
      if (link.endsWith('/b')) throw new TypeError('Failed to fetch')
      return new Response('no', { status: 403 })
    })
    store.want(want('a'), [])
    await settle()
    expect(store.cutOff).toBe(true)
    await vi.advanceTimersByTimeAsync(RETRY_MS[0] as number)
    expect(told).toEqual(['a network', 'a link'])
    expect(store.cutOff).toBe(false)
    store.want(want('a', 'b'), []) // one refused, the other with no network
    await settle()
    expect(store.cutOff).toBe(true)
    fetched.mockImplementation(async () => new Response('sound'))
    store.want([{ file: 'a', link: 'https://files.example.com/new' }], [])
    await vi.waitFor(() => expect(store.address('a')).not.toBeNull())
    expect(store.cutOff).toBe(false)
  })

  it('gives up an attempt that is silent, not one that is slow', async () => {
    let more: ReadableStreamDefaultController<Uint8Array> | undefined
    fetched.mockImplementation(async (_link, { signal }) => {
      const body = new ReadableStream<Uint8Array>({
        start(controller) {
          more = controller
          signal?.addEventListener('abort', () => controller.error(new Error('aborted')))
        },
      })
      return new Response(body)
    })
    store.want(want('a'), [])
    for (let i = 0; i < 4; i++) {
      await vi.advanceTimersByTimeAsync(STALLED_MS - 1000)
      more?.enqueue(new Uint8Array(10))
    }
    await vi.advanceTimersByTimeAsync(STALLED_MS - 1000)
    expect(told).toEqual([])
    await vi.advanceTimersByTimeAsync(1000)
    expect(told).toEqual(['a network'])
  })
})
