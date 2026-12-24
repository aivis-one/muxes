// What a tab keeps for itself, in sessionStorage: it outlives a page loaded again
// and the way to Telegram and back, and goes with the tab.
//
// - the address a person was at when they went to sign in;
// - what they have entered and not saved yet, a draft for each page with a form. A
//   draft is its person's: its key has their id, so whoever signs in after them in
//   the same tab does not see it, and it is taken away then.
//
// A browser may refuse it all (a private window, cookies turned off): the page works
// without.

const BACK = 'muxes.back'
const DRAFT = 'muxes.draft.'

function attempt<T>(what: () => T, otherwise: T): T {
  try {
    return what()
  } catch (error: unknown) {
    console.warn(`the browser keeps nothing for the page: ${String(error)}`)
    return otherwise
  }
}

export function keepAddress(path: string): void {
  attempt(() => window.sessionStorage.setItem(BACK, path), undefined)
}

// The address kept, once.
export function takeAddress(): string | null {
  return attempt(() => {
    const path = window.sessionStorage.getItem(BACK)
    window.sessionStorage.removeItem(BACK)
    return path
  }, null)
}

const key = (person: string, path: string) => `${DRAFT}${person}.${path}`

export function keepDraft(person: string, path: string, draft: unknown): void {
  attempt(() => window.sessionStorage.setItem(key(person, path), JSON.stringify(draft)), undefined)
}

export function draftOf(person: string, path: string): Record<string, unknown> | null {
  return attempt(() => {
    const found: unknown = JSON.parse(window.sessionStorage.getItem(key(person, path)) ?? 'null')
    return typeof found === 'object' ? (found as Record<string, unknown> | null) : null
  }, null)
}

export function dropDraft(person: string, path: string): void {
  attempt(() => window.sessionStorage.removeItem(key(person, path)), undefined)
}

// Take away every draft but those of `person`; of nobody -- every one.
export function dropDraftsBut(person: string | null): void {
  attempt(() => {
    for (const each of Object.keys(window.sessionStorage)) {
      if (each.startsWith(DRAFT) && (person === null || !each.startsWith(key(person, '')))) {
        window.sessionStorage.removeItem(each)
      }
    }
  }, undefined)
}
