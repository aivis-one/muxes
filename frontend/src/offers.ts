// What the guests offer to a party, by the API (backend/app/guests/router.py).
//
// The word of the host is of one offer by its number: said twice, or after the same was
// decided in the chat with the bot, it does nothing, and the answer says so. Every answer
// has the offers as they are after it.

import { call, type Said } from './remote'

export interface Offer {
  id: string
  title: string // text of other people, as the artist is; both may be empty
  artist: string
  seconds: number | null
  guest: string // '' -- the name may not be shown
  coming: boolean // taken, and on its way
  why: string | null // why the last yes came to nothing
}

export type BotState = 'on' | 'off' | 'lost'

export interface Offers {
  takes: boolean
  bot: BotState // may it write to the host; `lost` -- the last message did not come
  link: string
  most: number
  offers: Offer[]
}

export type Word = 'done' | 'passed' | 'over' | 'too_many' | 'no_room' | 'no_disk'

const BOTS: readonly unknown[] = ['on', 'off', 'lost'] satisfies BotState[]
const WORDS: readonly unknown[] = [
  'done',
  'passed',
  'over',
  'too_many',
  'no_room',
  'no_disk',
] satisfies Word[]

type Fields = Record<string, unknown>
const isFields = (raw: unknown): raw is Fields => typeof raw === 'object' && raw !== null
const isText = (raw: unknown) => typeof raw === 'string'

const isOffer = (raw: unknown): raw is Offer =>
  isFields(raw) &&
  [raw.id, raw.title, raw.artist, raw.guest].every(isText) &&
  (raw.seconds === null || typeof raw.seconds === 'number') &&
  (raw.why === null || isText(raw.why)) &&
  typeof raw.coming === 'boolean'

function read(raw: unknown): Offers | null {
  const good =
    isFields(raw) &&
    typeof raw.takes === 'boolean' &&
    BOTS.includes(raw.bot) &&
    isText(raw.link) &&
    String(raw.link).startsWith('https://') &&
    typeof raw.most === 'number' &&
    Array.isArray(raw.offers) &&
    raw.offers.every(isOffer)
  return good ? (raw as unknown as Offers) : null
}

const pathOf = (party: string) => `/api/v1/parties/${party}/offers`

export const offersOf = (origin: string, party: string): Promise<Said<Offers>> =>
  call(origin, 'GET', pathOf(party), undefined, read)

export const takeOffers = (origin: string, party: string, takes: boolean) =>
  call(origin, 'PUT', pathOf(party), { takes }, read)

export interface Decided {
  word: Word
  offers: Offers
}

export function decide(
  origin: string,
  party: string,
  offer: string,
  yes: boolean,
): Promise<Said<Decided>> {
  return call(origin, 'POST', `${pathOf(party)}/${offer}`, { yes }, (raw) => {
    const offers = isFields(raw) && WORDS.includes(raw.word) ? read(raw.offers) : null
    return offers && { word: (raw as Fields).word as Word, offers }
  })
}
