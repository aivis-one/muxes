// The bench of the probes: the built screen in Chrome, a source of the probe's own, and a
// storage on another origin whose answers the probe sets. The source lives here and in no
// other place: the build has none.

import { randomUUID } from 'node:crypto'
import { readFileSync, readdirSync } from 'node:fs'
import { createServer, type Server, type ServerResponse } from 'node:http'
import type { AddressInfo } from 'node:net'
import { chromium, type Browser, type Page } from 'playwright-core'
import type { Entry, Listener, ScreenEvent, Snapshot } from '../src/screen/form'
import primer, { type PackagePhrases } from '../nginx/package.js'
import type { Texts } from '../src/texts'

// The words are of the brand: MUXES_BRAND is where its repository lies (ci/clone_packages.py).
const BRAND = process.env.MUXES_BRAND
if (!BRAND) throw new Error('MUXES_BRAND is not set: the probes show the words of the brand')
export const texts = JSON.parse(readFileSync(`${BRAND}/texts/ui/ru.json`, 'utf-8')) as Texts
const NOTHING: PackagePhrases = { untitled: '', all: [] }
export const phrases = primer.checkTexts(`${BRAND}/texts`, 'src/texts.json').phrases.ru ?? NOTHING
export const CHROME = process.env.SCREEN_CHROME ?? '/usr/bin/google-chrome'
// The runner has no graphics card: SwiftShader draws, and makes the shaders of the four looks
// for a quarter of a minute before the page is there.
const OPENS_MS = 120_000

// The policy of the page, as nginx gives it. The storage of the bench stands for the API and the
// files; the one script of its own is let in by its nonce, and the recorder of the sound, a
// module the probe makes, by `blob:`.
const NONCE = 'the-bench'
export function policyFor(storage: string, tap = false): string {
  const template = readFileSync('nginx/default.conf.template', 'utf-8')
  const of = (name: string): string =>
    new RegExp(`map "" \\$${name} \\{\\s*default "(.*)";\\s*\\}`).exec(template)?.[1] ?? ''
  const policy = of('page_policy')
  if (!policy.includes("script-src 'self';")) throw new Error('no policy in the template')
  return policy
    .replace('$framed_by', of('framed_by'))
    .replace("script-src 'self'", `script-src 'self' 'nonce-${NONCE}'${tap ? ' blob:' : ''}`)
    .replace(/https:\/\/\$\{\w+\}/, storage)
    .replace(/ https:\/\/\$\{\w+\}/, '')
}

const PAGE = (
  script: string,
  phrases: PackagePhrases,
): string => `<!doctype html><meta charset="utf-8"><body><div id="here"></div>
<script type="module" nonce="${NONCE}">
import { mountScreen } from '/assets/${script}'
const bench = (window.bench = { events: [], to: null, refreshed: 0 })
bench.screen = mountScreen(document.getElementById('here'), {
  listen: (to) => ((bench.to = to), () => (bench.to = null)),
  send: (event) => bench.events.push({ ...event, at: performance.now() / 1000 }),
  begin: () => {},
  refresh: () => void bench.refreshed++,
}, ${JSON.stringify(texts).replaceAll('<', '\\u003c')},
Promise.resolve(${JSON.stringify(phrases).replaceAll('<', '\\u003c')}))
</script>`

export interface Answer {
  status?: number
  type?: string
  body?: Buffer
  cut?: boolean // the connection falls in the middle
  closed?: boolean // no word of whose page may read it
}

export interface Options {
  dist?: string
  webgl?: boolean // on, unless false
  frames?: boolean // the probe draws the frames itself: window.draw(ms)
  spectrum?: boolean // the probe says what is heard: window.heard
  tap?: boolean // the output of the sound is kept: window.output
  silent?: boolean // the fly has no phrases: the music, or midnight, is measured without her
  size?: { width: number; height: number }
  scale?: number // pixels of the picture for one of the page
  seed?: number // the time of the page is the probe's, `pass`, and chance has this seed
  wall?: number // with it: what the laptop's own clock shows at first, ms from 1970
  zone?: string // and its zone
}

// The server's clock as the page opens: noon of the last day of the year, a laptop knows nothing of it.
export const NOON = Date.UTC(2026, 11, 31, 12)

export type Told = ScreenEvent & { at: number }

declare global {
  interface Window {
    bench: {
      events: Told[]
      to: Listener
      refreshed: number
      screen: { unmount(): void }
    }
    draw(ms: number): void
    pass(ms: number, stage: boolean): void
    leap(ms: number): void
    still(): void
    heard: Uint8Array
    output: { at: number; samples: Float32Array }[]
    rate: number
    addresses: Set<string>
    locks: number
  }
}

const listening = (server: Server): Promise<string> =>
  new Promise((done) => {
    server.listen(0, '127.0.0.1', () => {
      done(`http://127.0.0.1:${(server.address() as AddressInfo).port}`)
    })
  })

export class Bench {
  readonly files = new Map<string, Answer>()
  readonly asked: string[] = []
  readonly console: string[] = []
  down = false
  slept = 0 // ms the page's clock stood while the server's went on
  private version = 0

  private constructor(
    readonly page: Page,
    readonly storage: string,
    private readonly browser: Browser,
    private readonly servers: Server[],
  ) {}

  static async open(options: Options = {}): Promise<Bench> {
    const { dist = 'dist', webgl = true, size = { width: 640, height: 360 } } = options
    const script = readdirSync(`${dist}/assets`).filter((name) => /^screen-.*\.js$/.test(name))
    if (script.length !== 1) throw new Error(`one screen in ${dist}, not ${script.length}`)
    let files = ''
    const pages = createServer((request, response) => {
      if (request.url === '/') {
        response
          .setHeader('Content-Type', 'text/html')
          .setHeader('Content-Security-Policy', policyFor(files, options.tap))
          .end(PAGE(script[0] as string, options.silent ? NOTHING : phrases))
      } else if (request.url === `/assets/${script[0]}`) {
        response.setHeader('Content-Type', 'text/javascript')
        response.end(readFileSync(`${dist}/assets/${script[0]}`))
      } else response.writeHead(404).end()
    })
    const state: { bench: Bench | null } = { bench: null }
    const storage = createServer((request, response) => {
      state.bench?.answer((request.url ?? '').split('?')[0]?.slice(1) ?? '', response)
    })
    const servers = [pages, storage]
    files = await listening(storage)
    const at = await listening(pages)
    const browser = await chromium.launch({
      executablePath: CHROME,
      // SwiftShader for the stage alone: what is flat is drawn faster by the plain way
      args: webgl
        ? [
            '--use-angle=swiftshader',
            '--enable-unsafe-swiftshader',
            '--ignore-gpu-blocklist',
            '--disable-accelerated-2d-canvas',
          ]
        : ['--disable-gpu'],
    })
    const { scale, zone } = options
    const page = await browser.newPage({
      viewport: size,
      deviceScaleFactor: scale ?? 1,
      ...(zone ? { timezoneId: zone } : {}),
    })
    const bench = new Bench(page, files, browser, servers)
    state.bench = bench
    page.on('console', (message) => bench.console.push(message.text()))
    page.on('pageerror', (error) => bench.console.push(`uncaught: ${error.message}`))
    try {
      await page.addInitScript(prepare, { ...options, webgl })
      await page.goto(at, { waitUntil: 'commit' })
      await bench.when(() => Boolean(window.bench?.to), null, OPENS_MS)
    } catch (error: unknown) {
      await bench.close() // one left behind would take the machine from those after it
      throw error
    }
    return bench
  }

  private answer(name: string, response: ServerResponse): void {
    this.asked.push(name)
    const file = this.files.get(name)
    if (this.down || !file) {
      response.destroy()
      return
    }
    const { status = 200, type = 'audio/wav', body = Buffer.alloc(0), cut, closed } = file
    response.statusCode = status
    if (!closed) response.setHeader('Access-Control-Allow-Origin', '*')
    response.setHeader('Content-Type', type)
    response.setHeader('Content-Length', body.length)
    if (cut) response.write(body.subarray(0, body.length / 2), () => response.destroy())
    else response.end(body)
  }

  // A track of the storage, and its place in a snapshot.
  entry(name: string, answer: Answer, sound: Partial<Entry> = {}): Entry {
    this.files.set(name, answer)
    return {
      play: randomUUID(),
      track: randomUUID(),
      title: `title of ${name}`,
      artist: '',
      said: `name of ${name}`,
      guest: null,
      from: 0,
      to: 12,
      loudness: -14,
      link: `${this.storage}/${name}?signature=secret-of-${name}`,
      file: randomUUID(),
      grid: null,
      ...sound,
    }
  }

  async tell(next: Entry[], more: Partial<Snapshot> = {}): Promise<Snapshot> {
    this.version = more.version ?? this.version + 1
    const look = { flies: 'new-year', scene: 'winter', light: 'show' }
    const snapshot: Snapshot = {
      version: this.version,
      state: 'live',
      look,
      playing: null,
      next,
      now: await this.now(),
      midnight: null,
      winter: false,
      invite: null,
      stage: 1,
      ...more,
    }
    await this.page.evaluate((raw) => window.bench.to.snapshot(raw), snapshot)
    return snapshot
  }

  // the server's time, ms from 1970
  async now(): Promise<number> {
    return NOON + this.slept + (await this.page.evaluate(() => performance.now()))
  }

  // midnight so many seconds from now
  async midnight(seconds: number): Promise<{ at: number; year: number }> {
    return { at: (await this.now()) + seconds * 1000, year: 2027 }
  }

  // Seconds of the page's own time, for a bench with a seed; the stage is drawn if asked for.
  async pass(seconds: number, stage = false): Promise<void> {
    const steps = Math.round(seconds * 60)
    for (let from = 0; from < steps; from += 60) {
      const count = Math.min(60, steps - from)
      await this.page.evaluate(
        ({ count, stage }) => {
          for (let i = 0; i < count; i++) window.pass(1000 / 60, stage)
        },
        { count, stage },
      )
    }
  }

  rehearse(id: string): Promise<void> {
    return this.page.evaluate((id) => window.bench.to.rehearse(id), id)
  }

  skip(play: string): Promise<void> {
    return this.page.evaluate((id) => window.bench.to.skip(id), play)
  }

  start(): Promise<void> {
    return this.page.click('.screen-start')
  }

  events(): Promise<Told[]> {
    return this.page.evaluate(() => window.bench.events)
  }

  // the events but `position`, each as "type play why"
  async story(): Promise<string[]> {
    const told = (await this.events()).filter(({ type }) => type !== 'position')
    return told.map((event) => line(event))
  }

  async until(event: ScreenEvent, seconds = 60): Promise<void> {
    const wanted = line(event)
    const end = Date.now() + seconds * 1000
    while (!(await this.story()).includes(wanted)) {
      if (Date.now() > end) throw new Error(`no "${wanted}" in ${(await this.story()).join(', ')}`)
      await this.pause(50)
    }
  }

  // Asked from here: the page's own timers may be in the hands of the probe.
  async when<T>(there: (given: T) => boolean, given: T, ms: number): Promise<void> {
    const end = Date.now() + ms
    while (!(await this.page.evaluate(there as (given: unknown) => boolean, given))) {
      if (Date.now() > end) throw new Error(`not in ${ms / 1000} s: ${there}`)
      await this.pause(50)
    }
  }

  async held(count: number, seconds = 30): Promise<void> {
    const same = (wanted: number): boolean => window.addresses.size === wanted
    await this.when(same, count, seconds * 1000)
  }

  pause(ms: number): Promise<void> {
    return new Promise((done) => setTimeout(done, ms))
  }

  // where the sounding track is, by what the page shows: the bar of its time
  position(): Promise<number> {
    return this.page.evaluate(
      () => (document.querySelector('.screen-progress') as HTMLProgressElement).value,
    )
  }

  text(part: string): Promise<string | null> {
    return this.page.textContent(`.screen-${part}`)
  }

  // what the screen itself wrote on the console: Chrome has lines of its own for a request
  own(): string {
    return this.console
      .filter((text) => !/^(Failed to load resource|Access to fetch)/.test(text))
      .join('\n')
  }

  // Whatever the probe is of, nothing on the page broke the policy.
  async close(): Promise<void> {
    await this.browser.close()
    for (const server of this.servers) server.close()
    const broken = this.console.filter((line) => line.includes('Content Security Policy'))
    if (broken.length > 0) throw new Error(`the policy of the page: ${[...new Set(broken)].join()}`)
  }
}

const line = (event: ScreenEvent): string =>
  [event.type, 'line' in event ? event.line : event.play, 'why' in event ? event.why : '']
    .join(' ')
    .trim()

// Runs in the page before anything of it.
function prepare({ webgl, frames, spectrum, tap, seed, wall }: Options): void {
  window.addresses = new Set()
  const { createObjectURL, revokeObjectURL } = URL
  URL.createObjectURL = (blob: Blob) => {
    const address = createObjectURL.call(URL, blob)
    if (blob.type !== 'text/javascript') window.addresses.add(address)
    return address
  }
  URL.revokeObjectURL = (address: string) => {
    window.addresses.delete(address)
    revokeObjectURL.call(URL, address)
  }
  window.locks = 0
  const request = navigator.wakeLock.request
  navigator.wakeLock.request = function (type) {
    window.locks++
    return request.call(this, type)
  }
  if (!webgl) {
    const { getContext } = HTMLCanvasElement.prototype
    HTMLCanvasElement.prototype.getContext = function (this: HTMLCanvasElement, kind: string) {
      return kind.startsWith('webgl') ? null : getContext.call(this, kind)
    } as typeof getContext
  }
  if (frames) {
    let waiting = new Map<number, FrameRequestCallback>()
    let count = 0
    window.requestAnimationFrame = (call) => (waiting.set(++count, call), count)
    window.cancelAnimationFrame = (id) => void waiting.delete(id)
    window.draw = (ms) => {
      const calls = waiting
      waiting = new Map()
      for (const call of calls.values()) call(ms)
    }
  }
  if (seed !== undefined) {
    let state = seed
    Math.random = () => (state = (state * 48271) % 2147483647) / 2147483647
    let page = 0
    let ahead = wall ?? 1_700_000_000_000
    const Real = Date
    const shown = (): number => ahead + page
    window.Date = class extends Real {
      constructor(...given: unknown[]) {
        super(...((given.length > 0 ? given : [shown()]) as [number]))
      }
      static now = shown
    } as DateConstructor
    performance.now = () => page
    window.leap = (ms) => (ahead += ms)
    let count = 0
    let first: FrameRequestCallback | null = null // the stage asks before all others
    let frames = new Map<number, FrameRequestCallback>()
    window.requestAnimationFrame = (call) => {
      first ??= webgl ? call : null
      frames.set(++count, call)
      return count
    }
    window.cancelAnimationFrame = (id) => void frames.delete(id)
    const timers = new Map<number, { call: () => void; at: number; every: number }>()
    const timer = (call: () => void, ms = 0, every = 0): number => {
      timers.set(++count, { call, at: page + ms, every })
      return count
    }
    const drop = (id: number): void => void timers.delete(id)
    Object.assign(window, {
      setTimeout: (call: () => void, ms?: number) => timer(call, ms),
      setInterval: (call: () => void, ms: number) => timer(call, ms, ms),
      clearTimeout: drop,
      clearInterval: drop,
    })
    window.pass = (ms, stage) => {
      page += ms
      for (const [id, each] of [...timers]) {
        if (each.at > page || !timers.has(id)) continue
        if (each.every > 0) each.at += each.every
        else timers.delete(id)
        each.call()
      }
      const calls = frames
      frames = new Map()
      for (const [id, call] of calls) {
        if (call === first && !stage) frames.set(id, call)
        else call(page)
      }
    }
    // the animations of the style go by the page's time, too
    const born = new WeakMap<Animation, number>()
    window.still = () => {
      for (const each of document.getAnimations()) {
        if (!born.has(each)) {
          born.set(each, page)
          each.pause()
        }
        const spent = page - (born.get(each) ?? page)
        if (spent >= Number(each.effect?.getComputedTiming().endTime)) each.finish()
        else each.currentTime = spent
      }
    }
  }
  if (spectrum) {
    window.heard = new Uint8Array(1024)
    AnalyserNode.prototype.getByteFrequencyData = (bins) => bins.set(window.heard)
  }
  if (tap) {
    window.output = []
    const { connect } = AudioNode.prototype as { connect: (...args: unknown[]) => AudioNode }
    const code = `registerProcessor('tap', class extends AudioWorkletProcessor {
      kept = new Float32Array(4096); count = 0; at = currentFrame
      process([input]) {
        // a busy machine passes this node by for some frames, though they are played
        if (this.count === 4096 || this.at + this.count !== currentFrame) {
          this.port.postMessage({ at: this.at, samples: this.kept.slice(0, this.count) })
          this.count = 0; this.at = currentFrame
        }
        if (input[0]) this.kept.set(input[0], this.count)
        else this.kept.fill(0, this.count, this.count + 128)
        this.count += 128
        return true
      }
    })`
    // music and midnight come to the loudspeakers each by its own way: what is kept is the sum
    const sums = new WeakMap<BaseAudioContext, GainNode>()
    const sumOf = (context: BaseAudioContext): GainNode => {
      const made = sums.get(context) ?? context.createGain()
      if (sums.has(context)) return made
      sums.set(context, made)
      window.rate = context.sampleRate
      const url = URL.createObjectURL(new Blob([code], { type: 'text/javascript' }))
      void context.audioWorklet.addModule(url).then(() => {
        const one = { numberOfOutputs: 0, channelCount: 1, channelCountMode: 'explicit' } as const
        const kept = new AudioWorkletNode(context, 'tap', one)
        kept.port.onmessage = ({ data }) => window.output.push(data)
        connect.call(made, kept)
      })
      return made
    }
    AudioNode.prototype.connect = function (this: AudioNode, ...args: unknown[]) {
      if (args[0] instanceof AudioDestinationNode) connect.call(this, sumOf(this.context))
      return connect.apply(this, args)
    } as typeof AudioNode.prototype.connect
  }
}
