// The parties of the person, by the API (backend/app/parties/router.py).
//
// The hours are those of the party's place, `YYYY-MM-DDTHH:MM`, both ways: the API
// makes moments of them and hours again, and the page counts none.

import { ask } from './access'
import type { Texts } from './texts'

export interface Form {
  name: string
  zone: string
  starts: string
  ends: string
}

// `closed` -- so long over that its music is gone: it is only read and deleted.
export type State = 'upcoming' | 'live' | 'ended' | 'closed'

export interface Party extends Form {
  id: string
  kept: string // how long its music is, by the same clock
  state: State
}

export type Field = keyof Form
export const FIELDS: readonly Field[] = ['name', 'zone', 'starts', 'ends']

// What is wrong with a field, as a sentence of the page.
export type Faults = Partial<Record<Field, keyof Texts>>

export type Outcome<T> =
  | { said: 'done'; value: T }
  | { said: 'faults'; faults: Faults }
  | { said: 'missing' } // no such party: another's, deleted, never was
  | { said: 'conflict' } // too many that are not over, or this one is closed
  | { said: 'out' } // nobody is signed in
  | { said: 'failed' }

const SENTENCES: Readonly<Record<Field, Readonly<Record<string, keyof Texts>>>> = {
  name: { empty: 'name_empty', too_long: 'name_too_long' },
  zone: { unknown: 'zone_unknown' },
  starts: { not_a_time: 'time_missing', no_such_hour: 'time_skipped', too_far: 'start_too_far' },
  ends: {
    not_a_time: 'time_missing',
    no_such_hour: 'time_skipped',
    before_start: 'end_before_start',
    too_short: 'end_too_short',
    too_long: 'end_too_long',
    past: 'end_past',
  },
}

const PATH = '/api/v1/parties'
const STATES: readonly unknown[] = ['upcoming', 'live', 'ended', 'closed'] satisfies State[]

function isParty(raw: unknown): raw is Party {
  if (typeof raw !== 'object' || raw === null) {
    return false
  }
  const given = raw as Record<string, unknown>
  const texts = ['id', 'kept', ...FIELDS].every((each) => typeof given[each] === 'string')
  return texts && STATES.includes(given.state)
}

// The fields the API names; null when it names none the page has. A word the page
// does not know is a sentence all the same.
function faultsOf(body: unknown): Faults | null {
  const fields = (body as { error?: { fields?: Record<string, unknown> } } | null)?.error?.fields
  const faults: Faults = {}
  for (const field of FIELDS) {
    const word = fields?.[field]
    if (typeof word === 'string') {
      const known = Object.hasOwn(SENTENCES[field], word) ? SENTENCES[field][word] : undefined
      faults[field] = known ?? 'field_wrong'
    }
  }
  return Object.keys(faults).length > 0 ? faults : null
}

async function call<T>(
  origin: string,
  method: string,
  path: string,
  body: unknown,
  read: (answer: Response) => Promise<T | null>,
): Promise<Outcome<T>> {
  try {
    const answer = await ask(origin, method, path, body)
    if (answer.ok) {
      const value = await read(answer)
      if (value !== null) {
        return { said: 'done', value }
      }
    } else if (answer.status === 401) {
      return { said: 'out' }
    } else if (answer.status === 404) {
      return { said: 'missing' }
    } else if (answer.status === 409) {
      return { said: 'conflict' }
    } else if (answer.status === 422) {
      const faults = faultsOf(await answer.json())
      if (faults !== null) {
        return { said: 'faults', faults }
      }
    }
    console.error(`the API answered ${answer.status} to ${method} of the parties`)
  } catch (error: unknown) {
    console.error(`the API did not answer ${method} of the parties: ${String(error)}`)
  }
  return { said: 'failed' }
}

async function readParty(answer: Response): Promise<Party | null> {
  const raw: unknown = await answer.json()
  return isParty(raw) ? raw : null
}

export function allParties(origin: string): Promise<Outcome<Party[]>> {
  return call(origin, 'GET', PATH, undefined, async (answer) => {
    const { parties } = (await answer.json()) as { parties?: unknown }
    return Array.isArray(parties) && parties.every(isParty) ? parties : null
  })
}

export function oneParty(origin: string, id: string): Promise<Outcome<Party>> {
  return call(origin, 'GET', `${PATH}/${id}`, undefined, readParty)
}

// `attempt` names one press of "Create": sent again with it, the API answers with
// the party the first one made.
export function createParty(origin: string, form: Form, attempt: string): Promise<Outcome<Party>> {
  return call(origin, 'POST', PATH, { ...form, attempt }, readParty)
}

export function changeParty(origin: string, id: string, form: Form): Promise<Outcome<Party>> {
  return call(origin, 'PUT', `${PATH}/${id}`, form, readParty)
}

// A new pass to the screen of the party; it is shown this once.
export function giveScreen(origin: string, id: string): Promise<Outcome<string>> {
  return call(origin, 'POST', `${PATH}/${id}/screens`, undefined, async (answer) => {
    const { token } = (await answer.json()) as { token?: unknown }
    return typeof token === 'string' && token !== '' ? token : null
  })
}

// Every pass of the party opens nothing any more, and its screens stop.
export function takeScreensBack(origin: string, id: string): Promise<Outcome<true>> {
  return call(origin, 'DELETE', `${PATH}/${id}/screens`, undefined, async () => true as const)
}

// Another code on the screen: whoever came by the one before is to come anew.
export function changeCode(origin: string, id: string): Promise<Outcome<true>> {
  return call(origin, 'POST', `${PATH}/${id}/guests/code`, undefined, async () => true as const)
}

export function removeParty(origin: string, id: string): Promise<Outcome<true>> {
  return call(origin, 'DELETE', `${PATH}/${id}`, undefined, async () => true as const)
}
