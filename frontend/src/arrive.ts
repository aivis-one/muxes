// A piece of the page that comes in a file of its own, asked for until it comes.
//
// Chrome asks the network again for a file that did not come (159, by hand: the connection
// cut, 404, 500, not a script, a piece of the piece, no network). A file that came and failed
// by itself is not asked for again: the browser gives the very same error, and it is told.
//
// After a release the file of an open page may be on the server no more. The page of the
// server names other scripts then, and this one is loaded again. No other reason loads it
// again: with the server down the browser would put a page of its own here, for good.

import { waitOf } from './unread'

const entry = (of: Document): string | null =>
  of.querySelector('script[type="module"][src]')?.getAttribute('src') ?? null

export async function released(): Promise<boolean> {
  try {
    const answer = await fetch('/', { cache: 'no-store', signal: AbortSignal.timeout(15_000) })
    if (!answer.ok) return false
    const now = entry(new DOMParser().parseFromString(await answer.text(), 'text/html'))
    const mine = entry(document)
    return now !== null && mine !== null && now !== mine
  } catch {
    return false
  }
}

export async function arrive<T>(
  load: () => Promise<T>,
  waiting: () => void,
  reload: () => void = () => window.location.reload(),
): Promise<T> {
  let before: unknown = null
  for (let tries = 0; ; tries += 1) {
    try {
      return await load()
    } catch (error: unknown) {
      if (!(error instanceof TypeError) || error === before) throw error
      before = error
      console.error(`a piece of the page has not come: ${String(error)}`)
    }
    waiting()
    await new Promise((done) => setTimeout(done, waitOf(tries)))
    if (await released()) reload()
  }
}
