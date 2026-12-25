// The Source of the server: the snapshots and the commands of a party, by one stream, and
// what the screen tells, one word after another (backend/app/screens).
//
// THE STREAM is read by fetch and not by EventSource: that one falls silent for ever after
// any refusal, a 503 too, and does not say which it was. A line that says nothing for
// SILENT_MS is dead -- the server speaks every fifteen seconds -- and is opened anew. The
// name of the page goes with it, so the server ends the old one.
//
// THE NUMBER of a snapshot is counted here. There is one stream at a time, and what comes
// later in it, or in the next one, was read later: neither a restart of the server nor its
// clock has a say.
//
// THE STAGE. Until the show is begun the screen looks and brings the tracks, and what
// it has to tell is kept: a track that does not play is told of once. The press takes the
// stage, naming the number the page saw, and then all that was kept goes, in its order.
//
// THE WORDS go one at a time, the next after the answer to the last. A word with no answer
// is said again until it has one: said twice it is one for the server. Of the places in a
// track the last alone waits. A failure of a link or of the network changes nothing in the
// queue and is not said: for a link a fresh snapshot is asked, at once, and then more and
// more seldom while it does not help.
//
// A word about a line the server has written is kept beyond the page as well (./owed.ts): the
// owner pays by it.
//
// THE REHEARSAL comes with the moment it was pressed. A line that stood may bring it when the
// owner has long forgotten it, so one pressed more than LATE_MS ago is passed by. The time is
// the server's (clock.ts). If the laptop slept, or its clock was set, that time may be behind
// and an old press would look new: it is judged after the snapshot of a new stream.
//
// A link, and the names of tracks, are never written to the console.

import { ServerClock } from './clock'
import type { ScreenEvent, Source } from './form'
import { isLineWord, owe, owedOf } from './owed'

// Why there is nothing more to do here. The first four are the server's words in the
// stream; `gone` -- the pass opens nothing: it is wrong, or taken back, or the party is no
// more, and it is not said which.
export type Over = 'elsewhere' | 'revoked' | 'deleted' | 'closed' | 'gone'
const ENDS: readonly unknown[] = ['elsewhere', 'revoked', 'deleted', 'closed'] satisfies Over[]

export interface ServerHooks {
  over(why: Over): void // the last word: the source is closed
  crowded(yes: boolean): void // the party has as many screens as it may
}

export const WAITS_MS = [1_000, 2_000, 4_000, 8_000, 15_000] as const
export const SILENT_MS = 40_000
export const ANSWER_MS = 15_000
export const LATE_MS = 10_000 // as long as a press waits on the server, too
const CROWDED_MS = 30_000
const LINK_WAITS_MS = [0, 5_000, 15_000, 30_000, 60_000] as const
const LINK_FORGOTTEN_MS = 300_000 // links that worked for so long: the next failure is a first

type To = Parameters<Source['listen']>[0]
type Fields = Record<string, unknown>
type Press = { id: string; at: number }
const at = (waits: readonly number[], tries: number): number =>
  waits[Math.min(tries, waits.length - 1)] as number

export class ServerSource implements Source {
  private readonly page = crypto.randomUUID()
  private readonly attempt = crypto.randomUUID()
  private readonly path: string
  private to: To | null = null
  private closed = false
  private version = 0
  private seen: number | null = null // the number of the stage, as the last snapshot has it
  private stage: number | null = null // that of this page
  private begun = false
  private words: ScreenEvent[] = []
  private telling = false
  private line = new AbortController()
  private readonly clock = new ServerClock()
  private held: { press: Press; line: AbortController } | null = null
  private readonly wakes = new Set<() => void>()
  private linkTries = 0
  private linkFailedAt = -Infinity
  private linkTimer: ReturnType<typeof setTimeout> | undefined

  constructor(
    api: string,
    private readonly party: string,
    private readonly hooks: ServerHooks,
  ) {
    this.path = `${api}/api/v1/screens/${party}`
    this.words = owedOf(party)
  }

  listen(to: To): () => void {
    this.to = to
    addEventListener('online', this.online)
    void this.follow()
    return () => this.close()
  }

  send(event: ScreenEvent): void {
    if (this.closed) return
    if (event.type === 'failed' && event.why !== 'file') {
      if (event.why === 'link') this.linkFailed()
      return
    }
    if (event.type === 'position') {
      const [first, ...rest] = this.words
      const waiting = this.telling && first ? rest : this.words // the first is being told
      const others = waiting.filter(({ type }) => type !== 'position')
      this.words = this.telling && first ? [first, ...others] : others
    }
    this.words.push(event)
    if (isLineWord(event)) owe(this.party, this.words)
    void this.tell()
  }

  begin(): void {
    this.begun = true
    void this.tell()
  }

  refresh(): void {
    this.line.abort()
    this.wake()
  }

  close(): void {
    this.closed = true
    this.to = null
    this.words = []
    removeEventListener('online', this.online)
    clearTimeout(this.linkTimer)
    this.line.abort()
    this.wake()
  }

  private readonly online = (): void => this.wake()

  private wake(): void {
    for (const wake of [...this.wakes]) wake()
  }

  private wait(ms: number): Promise<void> {
    return new Promise((done) => {
      const wake = (): void => {
        clearTimeout(timer)
        this.wakes.delete(wake)
        done()
      }
      const timer = setTimeout(wake, ms)
      this.wakes.add(wake)
    })
  }

  private over(why: Over): void {
    if (this.closed) return
    this.close()
    this.hooks.over(why)
  }

  // -- the stream --------------------------------------------------------------------------

  private async follow(): Promise<void> {
    let tries = 0
    while (!this.closed) {
      const line = (this.line = new AbortController())
      const before = this.version
      const rest = await this.listenOnce(line)
      if (this.closed) return
      if (this.version > before) tries = 0
      if (line.signal.aborted && this.line === line && rest === 'asked') continue
      await this.wait(typeof rest === 'number' ? rest : at(WAITS_MS, tries++))
    }
  }

  // One stream to its end. What comes after: 'asked' -- the next at once, a number -- so many
  // ms later, null -- as after any break.
  private async listenOnce(line: AbortController): Promise<'asked' | number | null> {
    let silent = false
    let timer: ReturnType<typeof setTimeout> | undefined
    const alive = (): void => {
      clearTimeout(timer)
      timer = setTimeout(() => {
        silent = true
        line.abort()
      }, SILENT_MS)
    }
    alive()
    const stage = this.stage === null ? '' : `&stage=${this.stage}`
    try {
      const answer = await fetch(`${this.path}/stream?page=${this.page}${stage}`, {
        method: 'GET',
        credentials: 'include',
        cache: 'no-store',
        signal: line.signal,
      })
      if (answer.status === 404) this.over('gone')
      if (answer.status === 429) {
        this.hooks.crowded(true)
        return CROWDED_MS
      }
      if (!answer.ok || !answer.body) return null
      this.hooks.crowded(false)
      const reader = answer.body.pipeThrough(new TextDecoderStream()).getReader()
      let text = ''
      for (;;) {
        const { done, value } = await reader.read()
        if (done || this.closed) return null
        alive()
        text += value
        const events = text.split('\n\n')
        text = events.pop() ?? '' // the last is not whole yet
        for (const each of events) this.hear(each)
      }
    } catch {
      // refused by the network, cut, silent, or asked anew
      return line.signal.aborted && !silent ? 'asked' : null
    } finally {
      clearTimeout(timer)
    }
  }

  private hear(event: string): void {
    const field = (name: string): string | undefined =>
      event
        .split('\n')
        .find((each) => each.startsWith(`${name}: `))
        ?.slice(name.length + 2)
    const name = field('event')
    if (!this.to || !name) return // a comment, or a word after the last one
    let data: Fields
    try {
      data = JSON.parse(field('data') ?? '') as Fields
    } catch {
      console.warn(`an event "${name}" of an unknown form is passed by`)
      return
    }
    if (name === 'snapshot') {
      if (Number.isSafeInteger(data.stage)) this.seen = data.stage as number
      this.clock.told(data.now)
      this.to.snapshot({ ...data, version: ++this.version })
      if (this.held && this.held.line !== this.line) this.rehearse(this.held.press)
      void this.tell()
    } else if (name === 'skip') {
      if (typeof data.play === 'string') this.to.skip(data.play)
    } else if (name === 'lines') {
      this.to.lines(data)
    } else if (name === 'rehearse') {
      const { id, at } = data
      if (typeof id !== 'string' || !Number.isFinite(at)) return
      const press = { id, at: at as number }
      if (this.clock.leapt()) {
        this.held = { press, line: this.line }
        this.refresh()
      } else this.rehearse(press)
    } else if (name === 'end') {
      this.over(ENDS.includes(data.why) ? (data.why as Over) : 'gone')
    }
  }

  private rehearse({ id, at }: Press): void {
    this.held = null
    const now = this.clock.now()
    if (now === null || now - at > LATE_MS) console.warn('an old rehearsal is passed by')
    else this.to?.rehearse(id)
  }

  private linkFailed(): void {
    if (this.linkTimer !== undefined) return // it is on its way
    const now = Date.now()
    if (now - this.linkFailedAt > LINK_FORGOTTEN_MS) this.linkTries = 0
    this.linkFailedAt = now
    this.linkTimer = setTimeout(
      () => {
        this.linkTimer = undefined
        this.refresh()
      },
      at(LINK_WAITS_MS, this.linkTries++),
    )
  }

  // -- the words ---------------------------------------------------------------------------

  private async tell(): Promise<void> {
    if (this.telling || !this.begun) return
    this.telling = true
    let tries = 0
    while (!this.closed) {
      const word = this.words[0]
      const takes = this.stage === null
      if (takes ? this.seen === null : !word) break // no snapshot yet; nothing to tell
      const answer = takes
        ? await this.post('stage', { seen: this.seen, attempt: this.attempt })
        : await this.post('events', { ...word, stage: this.stage })
      if (this.closed) return
      const status = answer?.status ?? 0
      if (status === 409) return this.over('elsewhere')
      if (status === 404) return this.over('gone')
      if (status === 0 || status === 408 || status === 429 || status >= 500) {
        await this.wait(at(WAITS_MS, tries++))
        continue
      }
      tries = 0
      if (!takes) {
        if (status >= 400) console.warn(`the server does not take "${word?.type}": ${status}`)
        this.words.shift()
        if (word && isLineWord(word)) owe(this.party, this.words)
      } else if (await this.taken(answer)) {
        this.refresh() // by the number of the stage the server tells when it is lost
      } else {
        await this.wait(at(WAITS_MS, WAITS_MS.length))
      }
    }
    this.telling = false
  }

  private async taken(answer: Response | null): Promise<boolean> {
    try {
      const { stage } = (await answer?.json()) as Fields
      if (Number.isSafeInteger(stage)) this.stage = stage as number
    } catch {
      console.warn('the server did not name the stage')
    }
    return this.stage !== null
  }

  private async post(to: string, body: unknown): Promise<Response | null> {
    try {
      return await fetch(`${this.path}/${to}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
        credentials: 'include',
        cache: 'no-store',
        signal: AbortSignal.timeout(ANSWER_MS),
      })
    } catch {
      return null
    }
  }
}
