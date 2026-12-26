// The evening of one screen: which track is next, what the source is told. It has the last
// snapshot, the store of the tracks and the player, and no picture and no words.
//
// The screen itself decides that a track is over and goes on to the next one; the server
// learns the order from the events. So `playing` of a snapshot is read only until something
// has sounded here: a page loaded again goes on from there.

import {
  readSnapshot,
  type Entry,
  type Look,
  type Midnight,
  type PartyState,
  type ScreenEvent,
  type Why,
} from './form'
import { analysisFor, entryOf, startingAt } from './show/audio/logic.js'
import type { WayOut } from './show/audio/out.js'
import { AutoDjPlayer, type PlayerTrack } from './show/audio/player.js'
import { beatGrid, type Counts } from './show/stage/grid.js'
import { TrackStore } from './store'

const POSITION_EVERY_MS = 5_000

interface Track extends PlayerTrack {
  entry: Entry
}

export type Trouble = 'ended' | 'nothing' | 'loading' | 'network'

export interface View {
  current: Entry | null
  next: Entry | null
  played: number // seconds of `length`, the time the track is given
  length: number
  trouble: Trouble | null
}

// What people hear at this moment, for whoever speaks over it.
export interface Heard {
  play: string
  said: string
  guest: string | null // as of an entry
  second: number // since the track began
  next: { play: string; said: string } | null // what is here to follow it, unless it is the same
}

export interface EveningHooks {
  send(event: ScreenEvent): void
  now(now: number): void
  midnight(midnight: Midnight | null): void
  look(look: Look): void
  invite(link: string | null): void
  changed(): void
  refused(): void // the browser wants a press again before it lets the page sound
}

export class Evening {
  private version = -Infinity
  private state: PartyState = 'upcoming'
  private next: Entry[] = []
  private winter = false
  private stage = 0
  private resume: (Entry & { second: number }) | null = null // until something has sounded
  private sounded = false
  private started = false // the show is begun
  private starting = false
  private closed = false
  private positionAt = 0
  private readonly done = new Set<string>() // plays that have sounded, or never will
  private readonly told = new Set<string>()
  private readonly held = new Map<string, Entry>() // track -> the entry its last file came with
  private readonly store: TrackStore
  private readonly player: AutoDjPlayer<Track>

  constructor(private readonly hooks: EveningHooks) {
    this.store = new TrackStore({
      brought: () => this.go(),
      failed: ({ file, link }, why) => {
        for (const entry of this.ahead()) {
          if (why === 'file' && this.here(entry)) continue // the file before it is good yet
          if (entry.file === file && (why !== 'link' || entry.link === link)) {
            this.fail(entry, why)
          }
        }
        this.go()
      },
    })
    this.player = new AutoDjPlayer<Track>({
      getNextTrack: () => this.ready(),
      onStarted: (track) => {
        this.sounded = true
        this.done.add(track.id)
        this.positionAt = performance.now()
        hooks.send({ type: 'started', play: track.id })
        this.go()
      },
      onFailed: (track) => {
        this.fail(track.entry, 'file')
        this.go()
      },
      onFinished: (track) => {
        hooks.send({ type: 'finished', play: track.id })
        this.go()
      },
      onProgress: () => {
        this.tellPosition()
        hooks.changed()
      },
    })
  }

  get analyser(): AnalyserNode | null {
    return this.player.analyser
  }

  // Where a voice or a bell may join the music; null while the browser lets nothing be heard.
  get way(): WayOut | null {
    return this.player.way
  }

  get season(): { winter: boolean; half: number } {
    return { winter: this.winter, half: Math.abs(this.stage % 2) }
  }

  get heard(): Heard | null {
    const { sounding, currentTrack, incoming, way } = this.player
    const track = [incoming, currentTrack].find((each) => each && each.id === sounding?.id)
    if (!sounding || !track || !way) return null
    const { play, said, guest } = track.entry
    const [first] = incoming && incoming !== track ? [incoming.entry] : this.ahead()
    const here = first && first.track !== track.entry.track && this.here(first)
    const next = here ? { play: first.play, said: first.said } : null
    return { play, said, guest, second: sounding.position - sounding.from, next }
  }

  // The plays that are still to sound, as far as they are known: the one the music goes over
  // to is among them.
  get coming(): string[] {
    const { incoming } = this.player
    return [...(incoming ? [incoming.entry] : []), ...this.ahead()].map(({ play }) => play)
  }

  receive(raw: unknown): void {
    const read = readSnapshot(raw)
    if (read === null) {
      console.warn('a snapshot of an unknown form is passed by')
      return
    }
    const { snapshot, broken } = read
    this.hooks.now(snapshot.now) // the time is good, though the rest be old
    if (snapshot.version <= this.version) return
    this.version = snapshot.version
    this.state = snapshot.state
    this.next = snapshot.next
    this.winter = snapshot.winter
    this.stage = snapshot.stage
    this.resume = snapshot.playing
    for (const play of broken) if (!this.done.has(play)) this.fail({ play, link: '' }, 'file')
    this.hooks.look(snapshot.look)
    this.hooks.invite(snapshot.invite)
    this.hooks.midnight(snapshot.midnight)
    if (!this.sounded && this.resume && this.resume.second >= this.resume.to - 1) {
      this.finishUnheard(this.resume.play)
    }
    this.go()
  }

  skip(play: string): void {
    if (!this.sounded && this.resume?.play === play) this.done.add(play) // not to be taken up
    this.player.leave(play)
    this.go()
  }

  begin(): void {
    this.started = true
    // by this very press, whether there is a track or not: midnight has sounds of its own
    this.player.ensureAudio().catch(() => console.warn('no sound yet'))
    this.go()
  }

  // For midnight: how loud the music is, and that it waits, to go on from the same second.
  level(value: number): void {
    this.player.fadeMusic(value)
  }

  rest(on: boolean): void {
    const woken = this.player.resting && !on
    this.player.rest(on)
    if (woken) this.go()
  }

  online(): void {
    this.store.again()
  }

  view(): View {
    const { currentTrack, incoming, position } = this.player
    const { cueIn = 0 } = currentTrack?.analysis ?? {}
    const length = this.player.leavesAt - cueIn
    return {
      current: currentTrack?.entry ?? null,
      next: incoming?.entry ?? this.ahead()[0] ?? null,
      played: Math.min(Math.max(0, position - cueIn), length),
      length,
      trouble: this.trouble(),
    }
  }

  close(): void {
    this.closed = true
    this.player.close()
    this.store.close()
  }

  private trouble(): Trouble | null {
    const silent = !this.player.currentTrack
    if (this.state === 'ended') return silent ? 'ended' : null
    if (this.store.cutOff) return 'network'
    if (!silent) return null
    return this.ahead().length > 0 ? 'loading' : 'nothing'
  }

  // What is still to sound, in order: to be brought, and to be played.
  private ahead(): Entry[] {
    if (this.state === 'ended') return []
    const first = !this.sounded && this.resume ? [this.resume] : []
    const plays = new Set(this.done)
    return [...first, ...this.next].filter(({ play }) => !plays.has(play) && plays.add(play))
  }

  // The first of them that is here: a track that is late does not hold up the others.
  private ready(): Track | null {
    for (const each of this.ahead()) {
      const here = this.here(each)
      if (here)
        return {
          id: each.play,
          url: here.url,
          analysis: analysisFor(here.entry),
          entry: here.entry,
        }
    }
    return null
  }

  // The file of an entry, if it has been brought. While a better one is on its way, the one
  // before it stands in for it, with the borders, the loudness and the grid that are its own.
  private here(entry: Entry): { url: string; entry: Entry } | null {
    const held = this.held.get(entry.track)
    for (const each of held ? [entry, held] : [entry]) {
      const url = this.store.address(each.file)
      if (url !== null) return { url, entry: { ...each, play: entry.play } }
    }
    return null
  }

  // Where the playing track is in its beat grid, for the light.
  counts = (): Counts | null => {
    const { currentTrack, position } = this.player
    return currentTrack && beatGrid(currentTrack.analysis.grid, position)
  }

  private go(): void {
    if (this.closed) return
    const { currentTrack, incoming } = this.player
    const kept = [currentTrack, incoming].flatMap((track) => (track ? [track.entry.file] : []))
    const ahead = this.ahead()
    for (const entry of ahead) {
      if (this.store.address(entry.file) !== null) this.held.set(entry.track, entry)
    }
    for (const [track, { file }] of this.held) {
      if (ahead.some((entry) => entry.track === track)) kept.push(file)
      else this.held.delete(track)
    }
    this.store.want(ahead, kept)
    this.player.step()
    void this.startSound()
    this.hooks.changed()
  }

  // The first track of all, or the first one after a silence.
  private async startSound(): Promise<void> {
    if (!this.started || this.starting) return
    this.starting = true
    let track: Track | null
    while (
      !this.closed &&
      !this.player.resting &&
      !this.player.currentTrack &&
      (track = this.ready())
    ) {
      const resumed = !this.sounded && track.id === this.resume?.play
      const at = resumed ? (this.resume?.second ?? 0) : 0
      try {
        // it was mixed in on the beat, if it is past that place: its hundred seconds are from there
        const entered = entryOf(track.analysis)
        if (entered !== undefined && at >= entered) {
          track = { ...track, analysis: startingAt(track.analysis, entered) }
        }
        await this.player.start(track, Math.max(at, track.entry.from))
      } catch (error: unknown) {
        if (this.closed) return
        if (error instanceof DOMException && error.name === 'NotAllowedError') {
          this.started = false
          this.hooks.refused()
          break
        }
        this.fail(track.entry, 'file')
      }
    }
    this.starting = false
    this.hooks.changed()
  }

  // Told once: of a link, once for each link.
  private fail({ play, link }: Pick<Entry, 'play' | 'link'>, why: Why): void {
    if (why === 'file') this.done.add(play)
    const key = why === 'link' ? `${play} ${link}` : `${play} ${why}`
    if (this.told.has(key)) return
    this.told.add(key)
    this.hooks.send({ type: 'failed', play, why })
  }

  private finishUnheard(play: string): void {
    this.done.add(play)
    this.hooks.send({ type: 'finished', play })
  }

  private tellPosition(): void {
    const { sounding } = this.player
    if (!sounding || performance.now() - this.positionAt < POSITION_EVERY_MS) return
    this.positionAt = performance.now()
    this.hooks.send({ type: 'position', play: sounding.id, second: sounding.position })
  }
}
