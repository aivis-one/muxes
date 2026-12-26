// The music of a party, by the API (backend/app/music/router.py), and the files on
// their way to it.
//
// A file takes two requests: a place for it, which is where most refusals come at
// once, and the file itself. The page counts its fingerprint first: a file that is
// there already is not sent again, so whoever was cut off half-way chooses the same
// folder and only the rest goes. The API believes none of it and counts anew.

import { shallowReactive } from 'vue'
import { ask } from './access'
import { language } from './clock'
import type { Texts } from './texts'

// Where a track of the starter set is from. The addresses are https, or it has none.
export interface Origin {
  source: string
  license: string
  license_url: string
}

export interface Track {
  id: string
  title: string // empty: nothing said it
  artist: string
  seconds: number | null
  verdict: string | null // what the measure found; null: it is still to come
  late: boolean // it is to come for longer than it should
  origin: Origin | null // of a track of the starter set
}

export interface Music {
  tracks: Track[]
  most: number
  used: number // bytes of all the parties of the person
  room: number
  starter: number | null // tracks of the starter set the party has not; null: no set
}

// What the starter set gave: so many tracks, and so many found no place.
export interface Given {
  added: number
  lacked: number
}

// What the API says no to at once, said by the page before a file is even read.
export const FILE_LARGEST = 50 * 2 ** 20

const WORDS = new Map<string, keyof Texts>([
  ['empty', 'file_empty'],
  ['too_big', 'file_too_big'],
  ['not_music', 'file_not_music'],
  ['alac', 'file_alac'],
  ['twice', 'file_twice'],
  ['too_many', 'file_too_many'],
  ['no_room', 'file_no_room'],
  ['broken', 'file_broken'],
  ['at_once', 'file_at_once'],
  ['no_disk', 'file_no_disk'],
])
const VERDICTS = new Map<string, keyof Texts>([
  ['silent', 'track_silent'],
  ['short', 'track_short'],
  ['lost', 'track_lost'],
])
// What may go well the second time.
const PASSING: readonly (keyof Texts)[] = [
  'file_broken',
  'file_unread',
  'file_failed',
  'file_no_disk',
]

// Why a track is not played, `null` -- it is, or is still to be measured. A word the
// page does not know is one that is not played all the same.
export function flaw(track: Track): keyof Texts | null {
  return track.verdict === null || track.verdict === 'ok'
    ? null
    : (VERDICTS.get(track.verdict) ?? 'track_unplayable')
}

export type Said<T> =
  | { said: 'done'; value: T }
  | { said: 'refused'; wrong: keyof Texts }
  | { said: 'conflict' | 'missing' | 'out' | 'failed' }

function isOrigin(raw: unknown): raw is Origin {
  const given = raw as Partial<Record<keyof Origin, unknown>> | null
  return (
    typeof given === 'object' &&
    given !== null &&
    typeof given.license === 'string' &&
    [given.source, given.license_url].every(
      (each) => typeof each === 'string' && each.startsWith('https://'),
    )
  )
}

function isTrack(raw: unknown): raw is Track {
  const given = raw as Partial<Record<keyof Track, unknown>> | null
  return (
    typeof given === 'object' &&
    given !== null &&
    [given.id, given.title, given.artist].every((each) => typeof each === 'string') &&
    (given.seconds === null || typeof given.seconds === 'number') &&
    (given.verdict === null || typeof given.verdict === 'string') &&
    typeof given.late === 'boolean' &&
    (given.origin === null || isOrigin(given.origin))
  )
}

function isMusic(raw: unknown): raw is Music {
  const given = raw as Partial<Record<keyof Music, unknown>> | null
  return (
    typeof given === 'object' &&
    given !== null &&
    Array.isArray(given.tracks) &&
    given.tracks.every(isTrack) &&
    [given.most, given.used, given.room].every((each) => typeof each === 'number') &&
    (given.starter === null || typeof given.starter === 'number')
  )
}

// What an answer says, whichever way it came. A word the page does not know is a
// refusal all the same.
function told<T>(status: number, body: unknown, read: (body: unknown) => T | null): Said<T> {
  if (status >= 200 && status < 300) {
    const value = read(body)
    return value === null ? { said: 'failed' } : { said: 'done', value }
  }
  if (status === 401) {
    return { said: 'out' }
  }
  if (status === 404) {
    return { said: 'missing' }
  }
  if (status === 409) {
    return { said: 'conflict' }
  }
  const word = (body as { error?: { fields?: { file?: unknown } } } | null)?.error?.fields?.file
  if (status === 422 && typeof word === 'string') {
    return { said: 'refused', wrong: WORDS.get(word) ?? 'file_wrong' }
  }
  return { said: 'failed' }
}

async function call<T>(
  origin: string,
  method: string,
  path: string,
  body: unknown,
  read: (body: unknown) => T | null,
): Promise<Said<T>> {
  try {
    const answer = await ask(origin, method, path, body)
    const given: unknown = answer.status === 204 ? null : await answer.json()
    const said = told(answer.status, given, read)
    if (said.said === 'failed') {
      console.error(`the API answered ${answer.status} to ${method} of the music`)
    }
    return said
  } catch (error: unknown) {
    console.error(`the API did not answer ${method} of the music: ${String(error)}`)
    return { said: 'failed' }
  }
}

const tracksOf = (party: string) => `/api/v1/parties/${party}/tracks`

export function musicOf(origin: string, party: string): Promise<Said<Music>> {
  return call(origin, 'GET', tracksOf(party), undefined, (raw) => (isMusic(raw) ? raw : null))
}

export function removeTrack(origin: string, party: string, track: string): Promise<Said<true>> {
  return call(origin, 'DELETE', `${tracksOf(party)}/${track}`, undefined, () => true as const)
}

export function takeStarter(origin: string, party: string): Promise<Said<Given>> {
  return call(origin, 'POST', `/api/v1/parties/${party}/starter`, undefined, (raw) => {
    const given = raw as Partial<Record<keyof Given, unknown>> | null
    return typeof given?.added === 'number' && typeof given.lacked === 'number'
      ? { added: given.added, lacked: given.lacked }
      : null
  })
}

function takePlace(
  origin: string,
  party: string,
  file: File,
  sha256: string,
): Promise<Said<string>> {
  const said = { name: file.name, size: file.size, sha256 }
  return call(origin, 'POST', tracksOf(party), said, (raw) => {
    const id = (raw as { id?: unknown } | null)?.id
    return typeof id === 'string' ? id : null
  })
}

// `fetch` does not tell how much of a body has gone.
function send(
  address: string,
  file: File,
  gone: (part: number) => void,
  started: (request: XMLHttpRequest) => void,
): Promise<Said<Track>> {
  return new Promise((resolve) => {
    const request = new XMLHttpRequest()
    request.open('PUT', address)
    request.withCredentials = true
    request.setRequestHeader('Content-Type', 'application/octet-stream')
    request.upload.onprogress = (event) => gone(event.total > 0 ? event.loaded / event.total : 0)
    request.onload = () => {
      let body: unknown = null
      try {
        body = JSON.parse(request.responseText)
      } catch {
        console.error(`the API answered ${request.status} to a file, and not in JSON`)
      }
      resolve(told(request.status, body, (raw) => (isTrack(raw) ? raw : null)))
    }
    // The network, or the nginx in front: its own refusals have no CORS.
    request.onerror = request.onabort = () => resolve({ said: 'failed' })
    started(request)
    request.send(file)
  })
}

async function fingerprint(file: File): Promise<string> {
  const digest = await crypto.subtle.digest('SHA-256', await file.arrayBuffer())
  return [...new Uint8Array(digest)].map((each) => each.toString(16).padStart(2, '0')).join('')
}

// -- the files on their way ----------------------------------------------------------

// `reading` -- its fingerprint and its place; `saving` -- it has gone, the API judges;
// `held` -- the person has as many files on their way as they may, in other tabs too.
export type Stage = 'waiting' | 'held' | 'reading' | 'sending' | 'saving' | 'refused'

export interface Upload {
  readonly key: number
  readonly name: string
  stage: Stage
  part: number // of the file that has gone, 0 to 1
  wrong: keyof Texts | null
  again: boolean // may be tried again
}

export interface Heard {
  stored: (track: Track, size: number) => void
  over: () => void // the party
  missing: () => void
  out: () => void
}

export const AT_ONCE = 2
export const HELD_MS = 5000

// Two files go at once, the rest wait. One that is held tries again by itself, and until
// then nobody after it does: they would hear the same. A refusal is one file's; a party that is over
// refuses every file that has no place yet, and one that is gone, or a session, ends
// them all.
export class Uploads {
  readonly list: Upload[] = shallowReactive([])
  private readonly files = new Map<number, File>()
  private readonly requests = new Map<number, XMLHttpRequest>()
  private readonly origin: string
  private readonly party: string
  private readonly heard: Heard
  private last = 0
  private going = 0

  constructor(origin: string, party: string, heard: Heard) {
    this.origin = origin
    this.party = party
    this.heard = heard
  }

  // How many hold a place of the party, or will ask for one.
  get awaited(): number {
    return this.list.filter((each) => each.stage !== 'refused').length
  }

  // `free` -- how many places the party has for them. A file refused before and
  // chosen again takes the place of its refusal.
  add(files: Iterable<File>, free: number): void {
    for (const file of files) {
      const before = this.list.find(
        (each) => each.stage === 'refused' && this.same(this.files.get(each.key), file),
      )
      if (before !== undefined) {
        this.drop(before)
      }
      const upload = shallowReactive<Upload>({
        key: (this.last += 1),
        name: file.name,
        stage: 'waiting',
        part: 0,
        wrong: null,
        again: false,
      })
      this.files.set(upload.key, file)
      this.list.push(upload)
      if (file.size === 0) {
        this.refuse(upload, 'file_empty')
      } else if (file.size > FILE_LARGEST) {
        this.refuse(upload, 'file_too_big')
      } else if (free <= 0) {
        this.refuse(upload, 'file_too_many')
      } else {
        free -= 1
      }
    }
    this.next()
  }

  // Once for each refusal: sent twice, a file would hold two places, and the track of the
  // second would be deleted as one that was cancelled.
  again(upload: Upload): void {
    if (!upload.again || !this.files.has(upload.key)) {
      return
    }
    upload.again = false
    upload.stage = 'waiting'
    upload.part = 0
    upload.wrong = null
    this.next()
  }

  // Cancelled, or a refusal that was read.
  drop(upload: Upload): void {
    const at = this.list.indexOf(upload)
    if (at >= 0) {
      this.list.splice(at, 1)
    }
    this.files.delete(upload.key)
    this.requests.get(upload.key)?.abort()
  }

  // The page goes, or the party has.
  stop(): void {
    for (const each of [...this.list]) {
      this.drop(each)
    }
  }

  private same(one: File | undefined, other: File): boolean {
    return one?.name === other.name && one.size === other.size
  }

  // Neither cancelled nor refused with the rest while something was on its way.
  private live(upload: Upload): boolean {
    return this.files.has(upload.key) && upload.stage !== 'refused'
  }

  private refuse(upload: Upload, wrong: keyof Texts): void {
    upload.stage = 'refused'
    upload.wrong = wrong
    upload.again = PASSING.includes(wrong)
  }

  private hold(upload: Upload): void {
    upload.stage = 'held'
    window.setTimeout(() => {
      if (upload.stage === 'held' && this.live(upload)) {
        upload.stage = 'waiting'
      }
      this.next()
    }, HELD_MS)
  }

  private next(): void {
    while (this.going < AT_ONCE && !this.list.some((each) => each.stage === 'held')) {
      const upload = this.list.find((each) => each.stage === 'waiting')
      if (upload === undefined) {
        return
      }
      upload.stage = 'reading'
      this.going += 1
      void this.carry(upload).then(() => {
        this.going -= 1
        this.next()
      })
    }
  }

  private async carry(upload: Upload): Promise<void> {
    const file = this.files.get(upload.key)
    if (file === undefined) {
      return
    }
    let sha256: string
    try {
      sha256 = await fingerprint(file)
    } catch (error: unknown) {
      console.error(`a file cannot be read: ${String(error)}`)
      this.refuse(upload, 'file_unread')
      return
    }
    let said = await this.once(upload, file, sha256)
    if (said?.said === 'conflict') {
      // The place has served: the browser sent the file twice by itself.
      said = await this.once(upload, file, sha256)
    }
    if (said === null || !this.live(upload)) {
      return
    }
    if (said.said === 'done') {
      this.drop(upload)
      this.heard.stored(said.value, file.size)
    } else if (said.said === 'refused' && said.wrong === 'file_at_once') {
      this.hold(upload)
    } else if (said.said === 'refused') {
      this.refuse(upload, said.wrong)
    } else if (said.said === 'out') {
      this.stop()
      this.heard.out()
    } else {
      this.refuse(upload, 'file_failed')
    }
  }

  // A place, and the file into it. `null` -- it was cancelled, or everything ended.
  private async once(upload: Upload, file: File, sha256: string): Promise<Said<Track> | null> {
    if (!this.live(upload)) {
      return null
    }
    upload.stage = 'reading'
    const place = await takePlace(this.origin, this.party, file, sha256)
    if (place.said === 'conflict') {
      for (const each of this.list.filter((one) =>
        ['waiting', 'held', 'reading'].includes(one.stage),
      )) {
        this.refuse(each, 'file_over')
      }
      this.heard.over()
      return null
    }
    if (place.said === 'missing') {
      this.stop()
      this.heard.missing()
      return null
    }
    if (place.said !== 'done') {
      return place
    }
    const back = () => removeTrack(this.origin, this.party, place.value)
    if (!this.live(upload)) {
      void back()
      return null
    }
    upload.stage = 'sending'
    upload.part = 0
    const said = await send(
      `${this.origin}/api/v1/uploads/${this.party}/${place.value}`,
      file,
      (part) => {
        upload.part = part
        if (part === 1 && upload.stage === 'sending') {
          upload.stage = 'saving'
        }
      },
      (request) => this.requests.set(upload.key, request),
    )
    this.requests.delete(upload.key)
    if (!this.live(upload)) {
      void back() // cancelled when it had gone whole: it may be a track already
      return null
    }
    return said
  }
}

// -- in words ------------------------------------------------------------------------

export function filled(text: string, values: Record<string, string>): string {
  return text.replace(/\{(\w+)\}/g, (whole, name: string) => values[name] ?? whole)
}

export function lengthOf(seconds: number): string {
  const whole = Math.round(seconds)
  const [hours, minutes] = [Math.floor(whole / 3600), Math.floor(whole / 60) % 60]
  const two = (value: number) => String(value).padStart(2, '0')
  const rest = two(whole % 60)
  return hours > 0 ? `${hours}:${two(minutes)}:${rest}` : `${minutes}:${rest}`
}

export function sizeOf(bytes: number): string {
  const [unit, value] =
    bytes < 2 ** 30
      ? (['megabyte', bytes / 2 ** 20] as const)
      : (['gigabyte', bytes / 2 ** 30] as const)
  const most = unit === 'gigabyte' ? 1 : 0
  return new Intl.NumberFormat(language(), {
    style: 'unit',
    unit,
    maximumFractionDigits: most,
  }).format(value)
}
