// The tracks of the next minutes, whole, in the memory of the page: with them the show goes
// on without a network. One is brought at a time, the nearest first; what is needed no more
// is let go at once, for a track is up to 50 MB.
//
// A link is a secret and an address of a person's file: nothing here writes it anywhere, and
// a failure is told by its kind alone.

import type { Why } from './form'

export interface Wanted {
  file: string // a track may get another one, at another address
  link: string
}

export interface StoreHooks {
  brought(): void
  failed(wanted: Wanted, why: Why): void
}

export const STALLED_MS = 20_000 // no byte for so long, and the attempt is over
export const RETRY_MS = [2_000, 4_000, 8_000, 16_000, 30_000] as const

interface Attempt {
  wanted: Wanted
  controller: AbortController
}

export class TrackStore {
  private readonly held = new Map<string, string>() // file -> its address in the memory
  private wanted: Wanted[] = []
  private readonly spent = new Set<string>() // links that gave a final refusal
  private readonly waits = new Map<string, { tries: number; until: number }>() // by file
  private attempt: Attempt | null = null
  private timer: ReturnType<typeof setTimeout> | undefined

  constructor(private readonly hooks: StoreHooks) {}

  address(file: string): string | null {
    return this.held.get(file) ?? null
  }

  // the last attempt at a track that is wanted now came to no answer
  get cutOff(): boolean {
    return this.waits.size > 0
  }

  // wanted: what is to be here, the nearest first; kept: what sounds now
  want(wanted: Wanted[], kept: readonly string[]): void {
    this.wanted = wanted
    const needed = new Set([...wanted.map(({ file }) => file), ...kept])
    for (const [file, address] of this.held) {
      if (needed.has(file)) continue
      URL.revokeObjectURL(address)
      this.held.delete(file)
    }
    for (const file of this.waits.keys()) if (!needed.has(file)) this.waits.delete(file)
    const links = new Set(wanted.map(({ link }) => link))
    for (const link of this.spent) if (!links.has(link)) this.spent.delete(link)
    if (this.attempt && !needed.has(this.attempt.wanted.file)) {
      this.attempt.controller.abort()
      this.attempt = null
    }
    this.go()
  }

  // the network is back: nobody waits for the next turn
  again(): void {
    for (const wait of this.waits.values()) wait.until = 0
    this.go()
  }

  close(): void {
    this.want([], [])
  }

  private go(): void {
    clearTimeout(this.timer)
    if (this.attempt) return
    const missing = this.wanted.filter(
      ({ file, link }) => !this.held.has(file) && !this.spent.has(link),
    )
    const now = performance.now()
    const until = ({ file }: Wanted): number => this.waits.get(file)?.until ?? 0
    const next = missing.find((each) => until(each) <= now)
    if (next) {
      void this.bring(next)
    } else if (missing.length > 0) {
      this.timer = setTimeout(() => this.go(), Math.min(...missing.map(until)) - now)
    }
  }

  private async bring(wanted: Wanted): Promise<void> {
    const attempt: Attempt = { wanted, controller: new AbortController() }
    this.attempt = attempt
    const got = await download(wanted.link, attempt.controller)
    if (this.attempt !== attempt) return // needed no more
    this.attempt = null
    if (got instanceof Blob) {
      this.held.set(wanted.file, URL.createObjectURL(got))
      this.waits.delete(wanted.file)
      this.hooks.brought()
    } else {
      if (got !== 'network') {
        this.spent.add(wanted.link)
        this.waits.delete(wanted.file) // the storage has answered: the network is there
      } else {
        const tries = this.waits.get(wanted.file)?.tries ?? 0
        const wait = RETRY_MS[Math.min(tries, RETRY_MS.length - 1)] as number
        this.waits.set(wanted.file, { tries: tries + 1, until: performance.now() + wait })
      }
      this.hooks.failed(wanted, got)
    }
    this.go()
  }
}

function whyOf(status: number): Why {
  if (status === 404 || status === 410) return 'file'
  if (status >= 500 || status === 408 || status === 429) return 'network'
  return 'link'
}

async function download(link: string, controller: AbortController): Promise<Blob | Why> {
  let stalled: ReturnType<typeof setTimeout> | undefined
  const alive = (): void => {
    clearTimeout(stalled)
    stalled = setTimeout(() => controller.abort(), STALLED_MS)
  }
  alive()
  try {
    const response = await fetch(link, {
      cache: 'no-store',
      credentials: 'omit',
      referrerPolicy: 'no-referrer',
      signal: controller.signal,
    })
    if (!response.ok || !response.body) {
      void response.body?.cancel()
      return whyOf(response.status)
    }
    const watched = new TransformStream<Uint8Array<ArrayBuffer>, Uint8Array<ArrayBuffer>>({
      transform(chunk, out) {
        alive()
        out.enqueue(chunk)
      },
    })
    const type = response.headers.get('Content-Type') ?? ''
    const body = response.body.pipeThrough(watched)
    const blob = await new Response(body, { headers: { 'Content-Type': type } }).blob()
    return blob.size > 0 ? blob : 'file'
  } catch {
    // no network, a refusal of CORS, a file cut short, silence: the page cannot tell them apart
    return 'network'
  } finally {
    clearTimeout(stalled)
  }
}
