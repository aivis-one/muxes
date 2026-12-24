// Who is signed in, as the page knows it: from the API and from nowhere else.
//
// Signing in is a step of the browser, not a call: the button leads to the API,
// the API to Telegram, and Telegram back. A sign-in that ended with none comes to
// the page with a word in the fragment of the address, `#login=<word>`; the words
// are the API's (backend/app/access/login.py, End).

import type { Texts } from './texts'

// `out` -- the API says nobody is signed in; `failed` -- it says nothing one can
// use, and who is signed in is not known.
export type Who =
  { state: 'in'; id: string; firstName: string | null } | { state: 'out' } | { state: 'failed' }

const ANSWER_MS = 15_000

// A call of the API with the session's cookie; `body` goes as JSON.
export function ask(
  apiOrigin: string,
  method: string,
  path: string,
  body?: unknown,
): Promise<Response> {
  return fetch(apiOrigin + path, {
    method,
    ...(body === undefined
      ? {}
      : { body: JSON.stringify(body), headers: { 'Content-Type': 'application/json' } }),
    credentials: 'include',
    cache: 'no-store',
    signal: AbortSignal.timeout(ANSWER_MS),
  })
}

export async function whoIsIn(apiOrigin: string): Promise<Who> {
  try {
    const answer = await ask(apiOrigin, 'GET', '/api/v1/me')
    if (answer.status === 401) {
      return { state: 'out' }
    }
    if (answer.ok) {
      const { id, first_name: name } = (await answer.json()) as Record<string, unknown>
      if (typeof id === 'string' && (typeof name === 'string' || name === null)) {
        return { state: 'in', id, firstName: name }
      }
    }
    console.error(`the API answered ${answer.status} to who is signed in`)
  } catch (error: unknown) {
    console.error(`the API did not say who is signed in: ${String(error)}`)
  }
  return { state: 'failed' }
}

// Whether the session is closed.
export async function signOut(apiOrigin: string): Promise<boolean> {
  try {
    const answer = await ask(apiOrigin, 'POST', '/auth/logout')
    if (answer.ok) {
      return true
    }
    console.error(`the API answered ${answer.status} to a sign-out`)
  } catch (error: unknown) {
    console.error(`the API did not answer a sign-out: ${String(error)}`)
  }
  return false
}

export function signInAddress(apiOrigin: string): string {
  return `${apiOrigin}/auth/telegram/start`
}

const SENTENCES = new Map<string, keyof Texts>([
  ['again', 'sign_in_again'],
  ['cancelled', 'sign_in_cancelled'],
  ['later', 'sign_in_later'],
  ['broken', 'sign_in_broken'],
])

// The sentence for the word in the fragment; null when there is no word. A word
// the page does not know is a fault of ours, as `broken` is.
export function refusal(hash: string): keyof Texts | null {
  const word = new URLSearchParams(hash.replace(/^#/, '')).get('login')
  return word === null ? null : (SENTENCES.get(word) ?? 'sign_in_broken')
}
