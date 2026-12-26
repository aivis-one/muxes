// The screen of a party: what stands before the guests, on a laptop by the loudspeakers.
//
// It is a piece of the build of its own (vite.config.ts). Its address, and the Source of the
// server, are of ./page.ts. It takes the whole window.
//
// Titles and artists are text of other people: they go in by textContent and nowhere else.

import { createCode } from './code'
import { Evening, type Trouble, type View } from './evening'
import type { Entry, Look, Source } from './form'
import { MidnightScene } from './midnight'
import { dress } from './dress'
import css from './screen.css?inline'
import { createMc } from './mc/mc'
import type { Phrases } from './mc/phrases'
import { cleanName } from './show/audio/logic.js'
import { layout } from './show/stage/layout.js'
import { createStage, type Stage } from './show/stage/stage.js'
import type { Texts } from '../texts'

// The source of the server (./server.ts) has the time by the same clock and is of another
// piece of the build. What it takes from this one is to be exported here by its name: else
// the build cuts the screen in two files, and the probes play one (vite.config.ts).
export { ServerClock } from './clock'
export { dress } from './dress'
export type { Entry, Listener, Look, Midnight, ScreenEvent, Snapshot, Source, Why } from './form'

export type ScreenTexts = Pick<
  Texts,
  | 'title'
  | 'untitled'
  | 'screen_start'
  | 'screen_code'
  | 'screen_now'
  | 'screen_next'
  | 'screen_order'
  | 'guest_unnamed'
  | 'screen_full'
  | 'screen_ended'
  | 'screen_nothing'
  | 'screen_loading'
  | 'screen_network'
  | 'screen_no_picture'
  | 'screen_warning'
  | 'midnight_soon'
  | 'midnight_greeting'
>

const REST_MS = 3_000
const AWAKE_EVERY_MS = 15_000

function part<Tag extends keyof HTMLElementTagNameMap>(
  tag: Tag,
  name: string,
  text = '',
): HTMLElementTagNameMap[Tag] {
  const made = document.createElement(tag)
  made.className = name
  made.textContent = text
  return made
}

const clock = (seconds: number): string =>
  `${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2, '0')}`

export function mountScreen(
  element: HTMLElement,
  source: Source,
  texts: ScreenTexts,
  phrases: Promise<Phrases>,
): { unmount(): void } {
  const root = part('div', 'screen')
  const now = part('div', 'screen-now')
  const current = part('p', 'screen-current')
  const next = part('p', 'screen-next')
  const order = part('p', 'screen-order')
  now.append(part('p', 'screen-label', texts.screen_now), current, order, next)
  const time = part('div', 'screen-time')
  const clockLine = part('div', 'screen-clock')
  const progress = part('progress', 'screen-progress')
  time.append(clockLine, progress)
  const status = part('div', 'screen-status')
  status.setAttribute('role', 'status')
  const noPicture = part('div', 'screen-no-picture', texts.screen_no_picture)
  noPicture.hidden = true
  const full = part('button', 'screen-full', texts.screen_full)
  full.type = 'button'
  const start = part('button', 'screen-start', texts.screen_start)
  start.type = 'button'
  const warning = part('p', 'screen-warning', texts.screen_warning)
  const undress = dress(css)
  root.append(now, time, status, noPicture, full, warning, start)
  element.append(root)

  // Without WebGL there is no picture, but the music and the words go on.
  let stage: Stage | null = null
  try {
    stage = createStage(texts.title.toUpperCase())
    root.prepend(stage.canvas)
  } catch {
    console.warn('no WebGL: the show has no picture')
    noPicture.hidden = false
  }

  const code = createCode(root, texts.screen_code)
  let invite: string | null = null

  const mc = createMc(
    root,
    (on) => stage?.talk(on),
    phrases,
    texts.guest_unnamed,
    (event) => source.send(event),
  )

  const troubles: Record<Trouble, string> = {
    ended: texts.screen_ended,
    nothing: texts.screen_nothing,
    loading: texts.screen_loading,
    network: texts.screen_network,
  }
  const named = (entry: Entry | null): string => {
    if (entry === null) return '—'
    const names = [entry.artist, entry.title].map(cleanName).filter((name) => name !== '')
    return names.join(' — ') || texts.untitled
  }
  const orderOf = (entry: Entry | null): string => {
    if (entry === null || entry.guest === null) return ''
    const guest = cleanName(entry.guest) || texts.guest_unnamed
    return texts.screen_order.replace('{guest}', () => guest)
  }
  const say = (line: HTMLElement, text: string): void => {
    if (line.textContent !== text) line.textContent = text
  }
  function render(view: View): void {
    say(current, named(view.current))
    say(order, orderOf(view.current))
    say(next, `${texts.screen_next}: ${named(view.next)}`)
    say(clockLine, view.current ? `${clock(view.played)} / ${clock(view.length)}` : '')
    progress.max = view.length || 1
    progress.value = view.played
    time.hidden = !start.hidden
    warning.hidden = start.hidden
    code.show(start.hidden ? invite : null) // it comes with the show
    say(status, view.trouble && start.hidden ? troubles[view.trouble] : '')
    if (evening.analyser && view.current) stage?.hear(evening.analyser, evening.counts)
  }

  const evening: Evening = new Evening({
    send: (event) => source.send(event),
    now: (now) => midnight.told(now),
    midnight: (at) => midnight.set(at),
    look: (look) => {
      if (midnight.running) waiting.look = look
      else stage?.wear(look)
    },
    invite: (link) => (invite = link),
    changed: () => {
      render(evening.view())
      mc.look(evening, midnight)
    },
    refused: () => (start.hidden = false),
  })

  // While midnight is on, neither the look nor the track is changed by a command: the last of
  // each waits for its end.
  const waiting: { look?: Look; skip?: string } = {}
  const midnight: MidnightScene = new MidnightScene({
    screen: root,
    words: { soon: texts.midnight_soon, greeting: texts.midnight_greeting },
    stage,
    music: { level: (value) => evening.level(value), rest: (on) => evening.rest(on) },
    way: () => evening.way,
    refresh: () => source.refresh(),
    over() {
      const { look, skip } = waiting
      delete waiting.look
      delete waiting.skip
      if (look) stage?.wear(look)
      if (skip !== undefined) evening.skip(skip)
    },
  })

  // The laptop does not go to sleep while the show runs: refused, or taken away while the
  // page is in view, the lock is asked for again.
  let awake: WakeLockSentinel | null = null
  let asking = false
  async function keepAwake(): Promise<void> {
    if (!start.hidden || asking || document.visibilityState !== 'visible') return
    if (awake && !awake.released) return
    asking = true
    try {
      awake = await navigator.wakeLock.request('screen')
      if (gone.signal.aborted) await awake.release()
    } catch {
      console.warn('the browser may let the laptop sleep')
    }
    asking = false
  }

  function fullScreen(): void {
    root.requestFullscreen().catch(() => console.warn('no full screen'))
  }

  let resting: ReturnType<typeof setTimeout> | undefined
  function stir(): void {
    root.classList.remove('rest')
    clearTimeout(resting)
    resting = setTimeout(() => root.classList.add('rest'), REST_MS)
  }

  function arrange(): void {
    const { u, now: at, bubble, code: corner } = layout(innerWidth, innerHeight)
    root.style.setProperty('--u', `${u}px`)
    const { x, y, w, h } = at
    Object.assign(now.style, {
      left: `${x}px`,
      top: `${y}px`,
      width: `${w}px`,
      height: `${h}px`,
    })
    mc.arrange(bubble, u)
    code.arrange(corner)
    full.style.right = `${innerWidth - corner.x + 1.6 * u}px`
  }

  const gone = new AbortController()
  const { signal } = gone
  start.addEventListener('click', () => {
    start.hidden = true
    render(evening.view())
    fullScreen()
    void keepAwake()
    source.begin()
    evening.begin()
  })
  full.addEventListener('click', fullScreen)
  root.addEventListener('pointermove', stir)
  addEventListener('resize', arrange, { signal })
  addEventListener('online', () => evening.online(), { signal })
  document.addEventListener(
    'fullscreenchange',
    () => (full.hidden = !!document.fullscreenElement),
    {
      signal,
    },
  )
  document.addEventListener('visibilitychange', () => void keepAwake(), { signal })
  const waking = setInterval(() => void keepAwake(), AWAKE_EVERY_MS)

  arrange()
  stir()
  render(evening.view())
  const deaf = source.listen({
    snapshot: (raw) => evening.receive(raw),
    skip(play) {
      if (midnight.running) waiting.skip = play
      else evening.skip(play)
    },
    rehearse: (id) => midnight.rehearse(id),
    lines: (raw) => mc.receive(raw),
  })

  return {
    unmount() {
      deaf()
      gone.abort()
      clearInterval(waking)
      clearTimeout(resting)
      mc.close()
      midnight.close()
      evening.close()
      stage?.close()
      void awake?.release()
      root.remove()
      undress()
    },
  }
}
