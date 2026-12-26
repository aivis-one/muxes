// For the specs: the page at an address of its own, and a stand-in of the API.

import { createHash } from 'node:crypto'
import { vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createWebHistory, type Router } from 'vue-router'
import HomePage from './HomePage.vue'
import type { Music, Track } from './music'
import type { Offer, Offers } from './offers'
import type { Party } from './parties'
import type { Remote, Turn } from './remote'
import { createPageRouter } from './router'
import names from './texts.json'
import type { Texts } from './texts'

export const API = 'https://api.example.com'
// The words are the brand's, and the specs do not know them: the text of a name is the name
// itself, with its placeholders: "music_count {count} {most}".
export const RU = Object.fromEntries(
  Object.entries<string[]>(names.keys).map(([name, holes]) => [
    name,
    [name, ...holes.map((hole) => `{${hole}}`)].join(' '),
  ]),
) as Texts
export const ME = `GET ${API}/api/v1/me`
export const LOGOUT = `POST ${API}/auth/logout`
export const LIST = `GET ${API}/api/v1/parties`
export const CREATE = `POST ${API}/api/v1/parties`
export const ID = '11111111-1111-4111-8111-111111111111'
export const AT = `/parties/${ID}`
export const READ = `GET ${API}/api/v1${AT}`
export const CHANGE = `PUT ${API}/api/v1${AT}`
export const REMOVE = `DELETE ${API}/api/v1${AT}`

export const MUSIC = `${READ}/tracks`
export const TAKE = `POST ${API}/api/v1${AT}/tracks`
export const STARTER = `POST ${API}/api/v1${AT}/starter`
export const REMOTE = `${READ}/remote`
export const OFFERS = `${READ}/offers`
export const TAKES = `PUT ${API}/api/v1${AT}/offers`
export const DECIDE = `POST ${API}/api/v1${AT}/offers`
export const TELL = `${API}/api/v1${AT}/remote`
export const UPLOADS = `${API}/api/v1/uploads/${ID}`

export type Answer = () => Response | Promise<Response>
export const says =
  (body: unknown, status = 200) =>
  () =>
    new Response(JSON.stringify(body), { status })
export const person = (name: string | null, id = 'anna') => says({ id, first_name: name })
export const nobody = says({}, 401)
export const gone = () => new Response(null, { status: 204 })
export const noNetwork: Answer = () => Promise.reject(new TypeError('Failed to fetch'))
export const faulty = (fields: Record<string, unknown>) =>
  says({ error: { class: 'invalid', message: 'x', fields } }, 422)

export const PARTY: Party = {
  id: ID,
  name: 'Новый год',
  zone: 'Asia/Omsk',
  starts: '2026-12-31T22:00',
  ends: '2027-01-01T04:00',
  kept: '2027-01-31T04:00',
  state: 'upcoming',
}

export const track = (id: string, given: Partial<Track> = {}): Track => ({
  id,
  title: id,
  artist: '',
  seconds: null,
  verdict: 'ok',
  late: false,
  origin: null,
  ...given,
})
export const music = (tracks: Track[] = [], given: Partial<Music> = {}): Music => ({
  tracks,
  most: 200,
  used: 0,
  room: 10 * 2 ** 30,
  starter: null,
  ...given,
})

export const turn = (track: string, given: Partial<Turn> = {}): Turn => ({
  play: `play-${track}`,
  track,
  title: track,
  artist: '',
  ...given,
})
export const remote = (given: Partial<Remote> = {}): Remote => ({
  screen: 'on',
  playing: null,
  skipping: false,
  scene: false,
  next: [],
  mix: 0,
  look: 'new-year',
  light: 'show',
  rehearsal: null,
  midnight: false,
  mc: { edge: 'usual', pace: 'usual', model: true, shown: 0, most: 600 },
  midnight_on: null,
  ...given,
})

export const offer = (id: string, given: Partial<Offer> = {}): Offer => ({
  ...{ id, title: id, artist: '', seconds: 221, guest: 'Анна', coming: false, why: null },
  ...given,
})
export const offers = (some: Offer[] = [], given: Partial<Offers> = {}): Offers => ({
  ...{ takes: true, bot: 'on', link: 'https://t.example.com/bot?start=host', most: 200 },
  offers: some,
  ...given,
})

// A file on its way: the spec says how much has gone, and what came back.
export class Sent {
  static all: Sent[] = []
  method = ''
  address = ''
  headers: Record<string, string> = {}
  withCredentials = false
  body: unknown = null
  status = 0
  responseText = ''
  aborted = false
  upload: { onprogress: ((event: object) => void) | null } = { onprogress: null }
  onload: (() => void) | null = null
  onerror: (() => void) | null = null
  onabort: (() => void) | null = null

  open(method: string, address: string): void {
    this.method = method
    this.address = address
  }
  setRequestHeader(name: string, value: string): void {
    this.headers[name] = value
  }
  send(body: unknown): void {
    this.body = body
    Sent.all.push(this)
  }
  abort(): void {
    this.aborted = true
    this.onabort?.()
  }
  async gone(part: number): Promise<void> {
    this.upload.onprogress?.({ loaded: part * 1000, total: 1000 })
    await settled()
  }
  async back(status: number, body: unknown): Promise<void> {
    this.status = status
    this.responseText = typeof body === 'string' ? body : JSON.stringify(body)
    this.onload?.()
    await settled()
  }
  async lost(): Promise<void> {
    this.onerror?.()
    await settled()
  }
}

export class Stand {
  answers: Record<string, Answer> = {
    [ME]: person('Анна'),
    [LOGOUT]: gone,
    [LIST]: says({ parties: [] }),
    [READ]: says(PARTY),
    [MUSIC]: says(music()),
    [REMOTE]: says(remote()),
    [OFFERS]: says(offers()),
  }
  asked: [string, RequestInit][] = []
  page: VueWrapper | null = null
  router: Router | null = null

  constructor() {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    vi.spyOn(console, 'warn').mockImplementation(() => {})
    // The browser counts it on another thread, and two files end in any order.
    vi.spyOn(crypto.subtle, 'digest').mockImplementation(async (kind, data) => {
      const hash = createHash(String(kind).replace('-', '').toLowerCase())
      return Uint8Array.from(hash.update(new Uint8Array(data as ArrayBuffer)).digest()).buffer
    })
    Sent.all = []
    vi.stubGlobal('XMLHttpRequest', Sent)
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string, init: RequestInit) => {
        const call = `${init.method} ${url}`
        this.asked.push([call, init])
        const answer = this.answers[call]
        if (answer === undefined) {
          throw new Error(`nobody asked for ${call}`)
        }
        return answer()
      }),
    )
  }

  // The page opened anew: nothing is left of the one before but what the browser keeps.
  async open(address = '/'): Promise<VueWrapper> {
    this.page?.unmount()
    window.history.replaceState(null, '', address)
    this.router = createPageRouter(createWebHistory())
    void this.router.push(address)
    await this.router.isReady()
    this.page = mount(HomePage, {
      props: { apiOrigin: API, texts: RU },
      global: { plugins: [this.router] },
      attachTo: document.body,
    })
    await settled()
    return this.page
  }

  async close(): Promise<void> {
    this.page?.unmount()
    await settled() // what a page asks as it goes
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
    window.sessionStorage.clear()
  }

  has(name: string): boolean {
    return (this.page as VueWrapper).find(`[data-test="${name}"]`).exists()
  }

  sees(name: string): string {
    return (this.page as VueWrapper).get(`[data-test="${name}"]`).text()
  }

  async press(name: string): Promise<void> {
    await (this.page as VueWrapper).get(`[data-test="${name}"]`).trigger('click')
    await settled()
  }

  async enter(field: string, value: string): Promise<void> {
    await (this.page as VueWrapper).get(`[name="${field}"]`).setValue(value)
  }

  entered(): Record<string, string> {
    const found: Record<string, string> = {}
    for (const each of (this.page as VueWrapper).findAll('[name]')) {
      const field = each.element as HTMLInputElement
      found[field.name] = field.value
    }
    return found
  }

  async submit(): Promise<void> {
    await (this.page as VueWrapper).get('form').trigger('submit')
    await settled()
  }

  calls(call: string): number {
    return this.asked.filter(([each]) => each === call).length
  }

  sent(call: string): Record<string, unknown>[] {
    return this.asked
      .filter(([each]) => each === call)
      .map(([, init]) => JSON.parse(String(init.body)) as Record<string, unknown>)
  }
}

// Answers read, the router gone where it was sent, the page drawn.
export async function settled(): Promise<void> {
  for (let turn = 0; turn < 4; turn += 1) {
    await flushPromises()
  }
}

export async function comesBack(): Promise<void> {
  document.dispatchEvent(new Event('visibilitychange'))
  await settled()
}
