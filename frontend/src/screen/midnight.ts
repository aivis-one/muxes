// Midnight on the screen: when it is, and what waits until it is over.
//
// The moment comes from the server in every snapshot, long ahead, and the time is the
// server's (clock.ts): so it comes by the hours of the party's place, whatever the laptop
// shows, and with no network. Where the scene is follows from the time alone: a page loaded
// again goes on from the right second, or has nothing to play.

import { ServerClock } from './clock'
import type { Midnight } from './form'
import type { WayOut } from './show/audio/out.js'
import { LEAD } from './show/midnight/clock.js'
import { createCheer } from './show/midnight/flies.js'
import { createScene, type Music } from './show/midnight/scene.js'
import { createSky } from './show/midnight/sky.js'
import { createSound } from './show/midnight/sound.js'
import { createView, type Words } from './show/midnight/view.js'
import { createTurn } from './show/stage/club.js'
import type { Stage } from './show/stage/stage.js'

const STEP_MS = 100

export interface MidnightHooks {
  screen: HTMLElement
  words: Words
  stage: Stage | null
  music: Music
  way(): WayOut | null // where its sounds go
  refresh(): void // a fresh snapshot is needed, for its `now`
  over(): void // the scene is over: what waited for it is put on
}

export class MidnightScene {
  private readonly clock = new ServerClock()
  private midnight: Midnight | null = null
  private rehearsal: { id: string; began: number } | null = null
  private readonly rehearsed = new Set<string>()
  private readonly scene: ReturnType<typeof createScene>
  private readonly timer: ReturnType<typeof setInterval>

  constructor(private readonly hooks: MidnightHooks) {
    const { screen, words, stage, music, way } = hooks
    const log = (error: unknown): void => {
      console.warn(`a part of midnight is left out: ${error instanceof Error ? error.name : '?'}`)
    }
    const sound = createSound(way)
    this.scene = createScene({
      view: createView(screen, words),
      sky: createSky(screen, stage?.mayBrighten ?? createTurn(), sound.burst),
      sound,
      music,
      cheer: stage ? createCheer(stage.flies, log) : { step() {}, stop() {} },
      log,
    })
    this.timer = setInterval(() => this.step(), STEP_MS)
  }

  get running(): boolean {
    return this.scene.running
  }

  // Its moment, and the time there is now, ms from 1970: for the fly, that has words of its own.
  get hour(): { midnight: number | null; at: number } {
    return { midnight: this.midnight?.at ?? null, at: this.clock.now() ?? Date.now() }
  }

  told(now: unknown): void {
    this.clock.told(now)
  }

  set(midnight: Midnight | null): void {
    this.midnight = midnight
  }

  // The same `id` again is the same command, brought twice.
  rehearse(id: string): void {
    if (this.rehearsed.has(id)) return
    this.rehearsed.add(id)
    const now = this.clock.now() ?? Date.now()
    const year = this.midnight?.year ?? new Date(now).getFullYear() + 1
    if (this.scene.rehearse(year)) this.rehearsal = { id, began: performance.now() }
    this.step()
  }

  close(): void {
    clearInterval(this.timer)
    this.scene.close()
  }

  private step(): void {
    const before = this.scene.running
    if (this.clock.leapt()) this.hooks.refresh()
    const now = this.clock.now()
    const { midnight, rehearsal } = this
    const t = now === null ? null : this.second(now, midnight)
    const trial = rehearsal ? (performance.now() - rehearsal.began) / 1000 - LEAD : null
    this.scene.step(t, midnight?.year ?? 0, trial)
    if (!this.scene.running || this.scene.real) this.rehearsal = null
    this.hooks.stage?.apart(this.turns())
    if (before && !this.scene.running) this.hooks.over()
  }

  // The digits are a light, too, one a second: for as long as they count the club has no turn.
  // Then it shares its turns with the rockets, and they are wider apart.
  private turns(): number | undefined {
    const { second } = this.scene
    if (second === null) return undefined
    return second >= -11 && second < 1 ? Infinity : 0.4
  }

  private begun: number | null = null // the midnight that is being played

  // The scene that has begun goes by the midnight it began with.
  private second(now: number, midnight: Midnight | null): number | null {
    if (!this.scene.real) this.begun = midnight?.at ?? null
    return this.begun === null ? null : (now - this.begun) / 1000
  }
}
