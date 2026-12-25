import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ServerClock } from './clock'

// The page's time and the laptop's clock by hand; the server's is `page` and a difference.
let page = 0
let wall = 0
const EPOCH = 1_798_000_000_000

beforeEach(() => {
  page = 5_000
  wall = 1_600_000_000_000
  vi.spyOn(performance, 'now').mockImplementation(() => page)
  vi.spyOn(Date, 'now').mockImplementation(() => wall + page)
})
afterEach(() => vi.restoreAllMocks())

describe('the time of the server', () => {
  it('is not known before the first snapshot, nor from a wrong one', () => {
    const clock = new ServerClock()
    clock.told(undefined)
    clock.told(NaN)
    clock.told('1798000000000')
    expect(clock.now()).toBeNull()
  })

  it('is that of the fastest delivery, and goes on by itself', () => {
    const clock = new ServerClock()
    clock.told(EPOCH + page - 3_000) // three seconds on its way
    expect(clock.now()).toBe(EPOCH + page - 3_000)
    page += 1_000
    clock.told(EPOCH + page - 40)
    page += 1_000
    clock.told(EPOCH + page - 900)
    page += 50 * 60_000
    expect(clock.now()).toBe(EPOCH + page - 40)
  })

  it('stays with the last it knew when no snapshot comes for hours', () => {
    const clock = new ServerClock()
    clock.told(EPOCH + page - 40)
    page += 5 * 3_600_000
    expect(clock.now()).toBe(EPOCH + page - 40)
  })

  // 50 millionths in six hours are a second
  it.each([50, -50])('keeps to a laptop whose quartz is off by %d millionths', (off) => {
    const clock = new ServerClock()
    let server = EPOCH
    for (let minute = 0; minute < 360; minute++) {
      clock.told(server - 30 - (minute % 7) * 20)
      server += 60_000
      page += 60_000 * (1 + off / 1e6)
    }
    expect(Math.abs((clock.now() as number) - server)).toBeLessThan(300)
  })

  it('sees a leap of the laptop once, and takes none of it for the time', () => {
    const clock = new ServerClock()
    clock.told(EPOCH + page)
    page += 60_000
    expect(clock.leapt()).toBe(false)
    wall -= 3_600_000
    expect(clock.leapt()).toBe(true)
    expect(clock.leapt()).toBe(false)
    expect(clock.now()).toBe(EPOCH + page)
  })

  it('is right again by the first snapshot after a sleep', () => {
    const clock = new ServerClock()
    clock.told(EPOCH + page)
    wall += 45_000 // the laptop slept: its clock went on, the page's stood
    expect(clock.leapt()).toBe(true)
    clock.told(EPOCH + 45_000 + page - 100)
    expect(clock.now()).toBe(EPOCH + 45_000 + page - 100)
  })
})
