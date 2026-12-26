import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { MidnightScene, type MidnightHooks } from './midnight'
import { musicLevel } from './show/midnight/clock.js'
import { createScene, type Parts } from './show/midnight/scene.js'
import { createTurn } from './show/stage/club.js'

type Did = string[]

function parts(did: Did, broken = ''): Parts {
  const act =
    (part: string, name: string) =>
    (...given: unknown[]): void => {
      if (part === broken) throw new Error('planted')
      did.push([name, ...given.map(String)].join(' '))
    }
  return {
    view: {
      soon: act('view', 'soon'),
      update: act('view', 'view'),
      remove: act('view', 'view off'),
    },
    sky: { launch: act('sky', 'launch'), stop: act('sky', 'sky off') },
    sound: {
      tick: act('sound', 'tick'),
      midnight: act('sound', 'bell'),
      clink: act('sound', 'clink'),
      stop: act('sound', 'sound off'),
    },
    music: { level: act('music', 'level'), rest: act('music', 'rest') },
    cheer: { step: act('cheer', 'cheer'), stop: act('cheer', 'cheer off') },
    log: () => did.push('log'),
  }
}

// from one second to another, ten steps a second
function run(scene: ReturnType<typeof createScene>, from: number, to: number, year = 2027): void {
  for (let i = Math.round(from * 10); i <= to * 10; i++) scene.step(i / 10, year, null)
}

describe('the scene', () => {
  it('goes its whole way, and the music comes back', () => {
    const did: Did = []
    run(createScene(parts(did)), -310, 80)
    const count = (what: string): number => did.filter((each) => each.startsWith(what)).length
    expect(did.filter((each) => each.startsWith('tick'))).toEqual(
      [10, 9, 8, 7, 6, 5, 4, 3, 2, 1].map((n) => `tick ${n}`),
    )
    expect([count('bell'), count('clink'), count('launch') > 60]).toEqual([1, 1, true])
    expect(did.indexOf('soon 300')).toBeGreaterThan(0)
    expect(did.filter((each) => each.startsWith('soon null')).length).toBeGreaterThan(100)
    expect(did.lastIndexOf('rest true')).toBeLessThan(did.indexOf('rest false'))
    expect(did.filter((each) => each.startsWith('level')).at(-1)).toBe('level 1')
    for (const off of ['view off', 'sky off', 'sound off', 'cheer off']) expect(count(off)).toBe(1)
    expect(did).not.toContain('log')
  })

  it.each(['view', 'sky', 'sound', 'cheer', 'music'])(
    'goes on without a part that fails: %s',
    (broken) => {
      const did: Did = []
      const scene = createScene(parts(did, broken))
      run(scene, -16, 80)
      expect(scene.running).toBe(false)
      expect(did).toContain('log')
      for (const [part, sign] of [
        ['view', 'view 1 2027'],
        ['sky', 'launch 2'],
        ['sound', 'bell'],
        ['cheer', 'cheer 1'],
      ]) {
        expect(did.includes(sign as string)).toBe(part !== broken)
      }
      if (broken === 'music') return
      expect(did).toContain('rest true')
      expect(did.lastIndexOf('rest false')).toBeGreaterThan(did.lastIndexOf('rest true'))
      expect(did.filter((each) => each.startsWith('level')).at(-1)).toBe('level 1')
    },
  )

  it('is played once for a year, though its moment is moved', () => {
    const did: Did = []
    const scene = createScene(parts(did))
    run(scene, -16, 80)
    did.length = 0
    run(scene, -400, 80)
    expect(did.filter((each) => each !== 'soon null')).toEqual([])
    run(scene, -16, 0, 2028)
    expect(did).toContain('tick 1')
  })

  it('is played for a year that was rehearsed', () => {
    const did: Did = []
    const scene = createScene(parts(did))
    scene.rehearse(2027)
    for (let i = -150; i <= 750; i++) scene.step(null, 0, i / 10)
    expect(scene.running).toBe(false)
    run(scene, -16, -14)
    expect(scene.real).toBe(true)
  })

  it.each([
    [65, false],
    [74.9, false],
    [75, true],
    [3600, true],
  ])('begun at second %d has rockets no more; nothing at all: %s', (t, nothing) => {
    const did: Did = []
    const scene = createScene(parts(did))
    scene.step(t, 2027, null)
    expect(scene.running).toBe(!nothing)
    if (nothing) expect(did).toEqual(['soon null'])
    expect(did.some((each) => /^(launch|bell|clink|tick)/.test(each))).toBe(false)
  })

  it('has the music away between -10 and 25, and softly on both sides', () => {
    const levels = [-13, -11, -10, 0, 24.9, 27.5, 30].map(musicLevel)
    expect(levels).toEqual([1, 0.5, 0, 0, 0, 0.5, 1])
  })
})

describe('the turn of the light', () => {
  it('comes no more than three times a second; what comes in one frame is one', () => {
    let now = 0
    const turn = createTurn(() => now)
    const given: number[] = []
    for (now = 0; now < 5000; now += 16) if (turn() && turn()) given.push(now)
    for (const from of given) {
      expect(given.filter((t) => t >= from && t < from + 1000).length).toBeLessThanOrEqual(3)
    }
    expect(given.length).toBeGreaterThan(12)
  })
})

describe('midnight on the screen', () => {
  const MIDNIGHT = 1_798_750_800_000
  let scene: MidnightScene
  let screen: HTMLElement
  let refreshed = 0
  let over = 0
  const levels: number[] = []
  const apart: (number | undefined)[] = []

  beforeEach(() => {
    vi.useFakeTimers()
    vi.setSystemTime(1_500_000_000_000)
    screen = document.createElement('div')
    document.body.append(screen)
    refreshed = over = levels.length = apart.length = 0
    vi.spyOn(console, 'warn').mockImplementation(() => {}) // there are no flies here
    const hooks: MidnightHooks = {
      screen,
      words: { soon: 'soon', greeting: 'happy' },
      stage: {
        canvas: document.createElement('canvas'),
        flies: [],
        mayBrighten: () => true,
        apart: (seconds) => void apart.push(seconds),
        wear() {},
        talk() {},
        hear() {},
        close() {},
      },
      music: { level: (value) => levels.push(value), rest: () => {} },
      way: () => null,
      refresh: () => refreshed++,
      over: () => over++,
    }
    scene = new MidnightScene(hooks)
  })
  afterEach(() => {
    scene.close()
    screen.remove()
    vi.useRealTimers()
    vi.restoreAllMocks()
  })
  const pass = (seconds: number): void => void vi.advanceTimersByTime(seconds * 1000)
  const digit = (): string | null => screen.querySelector('.mn-digit')?.textContent ?? null

  it('comes by the server, and is played out though its moment is moved', () => {
    scene.told(MIDNIGHT - 20_000)
    scene.set({ at: MIDNIGHT, year: 2027 })
    pass(16.05)
    expect(digit()).toBe('4')
    scene.set({ at: MIDNIGHT + 3_600_000, year: 2027 })
    pass(2)
    expect(digit()).toBe('2')
    scene.set(null)
    pass(4)
    expect(screen.querySelector('.mn-greet')?.textContent).toBe('happy')
    pass(75)
    expect([scene.running, over]).toEqual([false, 1])
    scene.set({ at: MIDNIGHT + 3_600_000, year: 2027 }) // the same year in another zone
    pass(3_600)
    expect(scene.running).toBe(false)
  })

  it('takes the turns of the club while the digits count, and shares them with the rockets', () => {
    scene.rehearse('one')
    const at = (seconds: number): number | undefined => {
      pass(seconds)
      return apart.at(-1)
    }
    expect(at(3.5)).toBe(0.4) // second -11.5
    expect(at(1)).toBe(Infinity)
    expect(at(11.4)).toBe(Infinity) // second 0.9
    expect(at(0.3)).toBe(0.4)
    expect(at(73)).toBe(0.4)
    expect(at(2)).toBeUndefined() // it is over: as ever
  })

  // the owner switches it: a snapshot comes with a moment, or with none
  it.each([
    ['an hour', 3600],
    ['a minute', 60],
    ['eighteen seconds', 18],
  ])('switched off %s before, leaves the music alone, and nothing on the screen', (_, before) => {
    scene.told(MIDNIGHT - before * 1000)
    scene.set({ at: MIDNIGHT, year: 2027 })
    pass(1)
    expect(screen.textContent.startsWith('soon')).toBe(before < 300)
    scene.set(null)
    pass(0.2)
    expect(screen.textContent).toBe('')
    pass(before + 100)
    expect([scene.running, over, levels]).toEqual([false, 0, []])
    // the words of the fly go by the same moment
    expect(scene.hour.midnight).toBeNull()
  })

  it('switched off and on again comes in its time; on again after it, does not come', () => {
    scene.told(MIDNIGHT - 60_000)
    scene.set(null)
    pass(20)
    scene.set({ at: MIDNIGHT, year: 2027 })
    pass(35.05)
    expect(digit()).toBe('5')
    pass(100)
    expect(over).toBe(1)
    scene.set(null)
    pass(1)
    scene.set({ at: MIDNIGHT, year: 2027 })
    pass(100)
    expect([scene.running, over]).toEqual([false, 1])
  })

  it('has none without a moment, or before the time is known', () => {
    scene.set({ at: Date.now() + 5_000, year: 2027 })
    pass(10)
    scene.told(MIDNIGHT)
    scene.set(null)
    pass(100)
    expect([screen.childElementCount, over]).toEqual([0, 0])
  })

  it('is rehearsed any day, by each command once, and gives way to the real one', () => {
    scene.rehearse('one')
    expect(scene.running).toBe(true)
    pass(6.05)
    expect(digit()).toBe('9')
    scene.rehearse('two') // it is on already
    pass(85)
    expect([scene.running, over]).toEqual([false, 1])
    scene.rehearse('one')
    scene.rehearse('two')
    pass(1)
    expect(scene.running).toBe(false)

    scene.told(MIDNIGHT - 60_000)
    scene.set({ at: MIDNIGHT, year: 2027 })
    scene.rehearse('three')
    pass(44.95)
    expect(screen.querySelector('.mn-high')).toBeNull() // second 30: the year is gone
    expect(over).toBe(1)
    pass(10.1) // five seconds before the real one
    expect(digit()).toBe('5')
    pass(90)
    expect(over).toBe(2)
    scene.rehearse('four') // and after it, too
    expect(scene.running).toBe(true)
  })

  it('asks for a fresh snapshot when the clock of the laptop leaps', () => {
    pass(5)
    expect(refreshed).toBe(0)
    vi.setSystemTime(Date.now() + 40_000)
    pass(0.1)
    expect(refreshed).toBe(1)
  })
})
