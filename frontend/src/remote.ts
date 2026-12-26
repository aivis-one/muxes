// The remote of a party, by the API (backend/app/remote/router.py).
//
// A command names what it is about, as the page has seen it: which playing it leaves, how
// many shuffles there were, which press it is. So one sent twice, or from an old tab, does
// one thing. Every answer has the remote as it is after it.

import { ask } from './access'
import type { Texts } from './texts'

export interface Turn {
  play: string // one playing: the same track again is another
  track: string
  title: string // text of other people, as the artist is; both may be empty
  artist: string
}

export interface Sounding extends Turn {
  second: number // how long it had sounded, by the last word of the screen,
  ago: number | null // so many seconds before the answer; null: not known
}

export type ScreenState = 'none' | 'open' | 'on'
export type Stage = 'waiting' | 'on' | 'lost' | 'over'

// How the fly that leads the party speaks (backend/app/mc/settings.json).
export interface Fly {
  edge: string
  pace: string
  model: boolean // a language model writes for her too
  shown: number // its lines that were on the screen,
  most: number // of so many there may be
}

export interface Remote {
  screen: ScreenState
  playing: Sounding | null
  skipping: boolean // asked to leave what sounds, and has not yet
  scene: boolean // midnight is on the screen, and what is asked waits for its end
  next: Turn[]
  mix: number
  look: string
  light: string
  rehearsal: Stage | null
  midnight: boolean // the true one is near
  mc: Fly
  midnight_on: boolean | null // whether the owner wants its scene; null: its hours have none
}

export type Word = 'done' | 'passed' | 'nothing_next' | 'nothing_to_mix' | 'no_screen' | 'midnight'

export type Said<T> =
  { said: 'done'; value: T } | { said: 'conflict' | 'missing' | 'out' | 'failed' }

// The names the server takes, with the words for them; that they are the screen's is held
// by looks.spec.ts.
export const LOOKS: readonly (readonly [string, keyof Texts])[] = [
  ['new-year', 'look_new_year'],
  ['neon', 'look_neon'],
  ['golden', 'look_golden'],
  ['plain', 'look_plain'],
]
export const LIGHTS: readonly (readonly [string, keyof Texts])[] = [
  ['show', 'light_show'],
  ['colours', 'light_colours'],
  ['off', 'light_off'],
]

// The third is what the choice means.
export const EDGES: readonly (readonly [string, keyof Texts, keyof Texts])[] = [
  ['mild', 'mc_mild', 'mc_mild_hint'],
  ['usual', 'mc_usual', 'mc_usual_hint'],
  ['harsh', 'mc_harsh', 'mc_harsh_hint'],
]
export const PACES: readonly (readonly [string, keyof Texts])[] = [
  ['rare', 'pace_rare'],
  ['usual', 'pace_usual'],
  ['often', 'pace_often'],
]

const SCREENS: readonly unknown[] = ['none', 'open', 'on'] satisfies ScreenState[]
const STAGES: readonly unknown[] = ['waiting', 'on', 'lost', 'over'] satisfies Stage[]
const WORDS: readonly unknown[] = [
  'done',
  'passed',
  'nothing_next',
  'nothing_to_mix',
  'no_screen',
  'midnight',
] satisfies Word[]

type Fields = Record<string, unknown>
const isFields = (raw: unknown): raw is Fields => typeof raw === 'object' && raw !== null
const isText = (raw: unknown) => typeof raw === 'string'
const isNumber = (raw: unknown) => typeof raw === 'number'

const isTurn = (raw: unknown): raw is Turn =>
  isFields(raw) && [raw.play, raw.track, raw.title, raw.artist].every(isText)

const isSounding = (raw: unknown): raw is Sounding =>
  isTurn(raw) &&
  isNumber((raw as Sounding).second) &&
  ((raw as Sounding).ago === null || isNumber((raw as Sounding).ago))

const isFly = (raw: unknown): raw is Fly =>
  isFields(raw) &&
  [raw.edge, raw.pace].every(isText) &&
  [raw.shown, raw.most].every(isNumber) &&
  typeof raw.model === 'boolean'

export function isRemote(raw: unknown): raw is Remote {
  return (
    isFields(raw) &&
    SCREENS.includes(raw.screen) &&
    (raw.playing === null || isSounding(raw.playing)) &&
    Array.isArray(raw.next) &&
    raw.next.every(isTurn) &&
    [raw.skipping, raw.scene, raw.midnight].every((each) => typeof each === 'boolean') &&
    (raw.midnight_on === null || typeof raw.midnight_on === 'boolean') &&
    isNumber(raw.mix) &&
    [raw.look, raw.light].every(isText) &&
    (raw.rehearsal === null || STAGES.includes(raw.rehearsal)) &&
    isFly(raw.mc)
  )
}

// An answer of the API about a party that is led, read by `read`.
export async function call<T>(
  origin: string,
  method: string,
  path: string,
  body: unknown,
  read: (raw: unknown) => T | null,
): Promise<Said<T>> {
  try {
    const answer = await ask(origin, method, path, body)
    if (answer.ok) {
      const value = read(await answer.json())
      if (value !== null) {
        return { said: 'done', value }
      }
    } else if (answer.status === 401) {
      return { said: 'out' }
    } else if (answer.status === 404) {
      return { said: 'missing' }
    } else if (answer.status === 409) {
      return { said: 'conflict' }
    }
    console.error(`the API answered ${answer.status} to ${method} of the remote`)
  } catch (error: unknown) {
    console.error(`the API did not answer ${method} of the remote: ${String(error)}`)
  }
  return { said: 'failed' }
}

const pathOf = (party: string) => `/api/v1/parties/${party}/remote`

export function remoteOf(origin: string, party: string): Promise<Said<Remote>> {
  return call(origin, 'GET', pathOf(party), undefined, (raw) => (isRemote(raw) ? raw : null))
}

export interface Told {
  word: Word
  remote: Remote
}

export type Command =
  | { name: 'skip'; play: string }
  | { name: 'shuffle'; mix: number }
  | { name: 'look'; look: string }
  | { name: 'look'; light: string }
  | { name: 'mc'; edge: string }
  | { name: 'mc'; pace: string }
  | { name: 'rehearse'; id: string }

export function tell(origin: string, party: string, command: Command): Promise<Said<Told>> {
  const { name, ...body } = command
  const method = name === 'look' || name === 'mc' ? 'PUT' : 'POST'
  return call(origin, method, `${pathOf(party)}/${name}`, body, (raw) =>
    isFields(raw) && WORDS.includes(raw.word) && isRemote(raw.remote)
      ? { word: raw.word as Word, remote: raw.remote }
      : null,
  )
}

// The switch of midnight. `scene` -- it is on the screen now, and is played out.
export interface Switched {
  came: 'done' | 'scene'
  on: boolean
}

export function switchMidnight(
  origin: string,
  party: string,
  on: boolean,
): Promise<Said<Switched>> {
  return call(origin, 'PUT', `/api/v1/parties/${party}/midnight`, { on }, (raw) =>
    isFields(raw) && (raw.came === 'done' || raw.came === 'scene') && typeof raw.on === 'boolean'
      ? { came: raw.came, on: raw.on }
      : null,
  )
}

// The screen says where it is every five seconds. When it has been silent for longer than
// three of its words, the time stands: the page does not make up what nobody plays.
export const SILENT_S = 15

export function secondOf(playing: Sounding | null, since: number): number | null {
  if (playing === null) {
    return null
  }
  return playing.second + (playing.ago === null ? 0 : Math.min(playing.ago + since, SILENT_S))
}
