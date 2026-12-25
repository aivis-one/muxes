import { afterEach, describe, expect, it, vi } from 'vitest'
import { browserZone, clockInWords, termInWords, zoneLabel, zones } from './clock'
import { RU } from './standin'

afterEach(() => {
  vi.useRealTimers()
  vi.restoreAllMocks()
})

describe('the zones to choose from', () => {
  it('are those of Russia first, from the west, by their cities', () => {
    const { russia, other } = zones('Europe/Moscow', RU)
    expect(russia.map(({ label }) => label)).toEqual([
      'city_kaliningrad',
      'city_moscow',
      'city_samara',
      'city_yekaterinburg',
      'city_omsk',
      'city_krasnoyarsk',
      'city_irkutsk',
      'city_yakutsk',
      'city_vladivostok',
      'city_magadan',
      'city_kamchatka',
    ])
    expect(other.length).toBeGreaterThan(300)
    const ids = [...russia, ...other].map(({ id }) => id)
    expect(new Set(ids).size).toBe(ids.length)
    const labels = other.map(({ label }) => label)
    expect(labels).toEqual([...labels].sort((a, b) => a.localeCompare(b, 'ru')))
  })

  it('have the one chosen, known to the browser or not', () => {
    const has = (id: string) => zones(id, RU).other.filter((each) => each.id === id)
    expect(has('Asia/Tbilisi')).toHaveLength(1)
    expect(has('Mars/Olympus')).toEqual([{ id: 'Mars/Olympus', label: 'Mars/Olympus' }])
    expect(zones('', RU).other.some(({ id }) => id === '')).toBe(false)
  })

  it('are Russia and the one chosen in a browser that tells none', () => {
    vi.spyOn(Intl, 'supportedValuesOf').mockReturnValue([])
    expect(zones('UTC', RU).other.map(({ id }) => id)).toEqual(['UTC'])
  })

  it('begin with the browser’s own', () => {
    expect(browserZone()).toBe(new Intl.DateTimeFormat().resolvedOptions().timeZone)
    expect(zoneLabel('Asia/Kamchatka', RU)).toBe('city_kamchatka')
  })
})

describe('the hours in words', () => {
  it('are those of the clock, wherever the browser is', () => {
    vi.useFakeTimers({ toFake: ['Date'], now: new Date('2026-12-24T12:00:00Z') })
    expect(clockInWords('2026-12-31T22:00')).toMatch(/^31 декабря.* 22:00$/)
    expect(clockInWords('2027-01-01T00:00')).toMatch(/^1 января 2027.* 00:00$/)
    // an hour that a browser in Berlin does not have
    expect(clockInWords('2027-03-28T02:30')).toMatch(/^28 марта 2027.* 02:30$/)
    expect(termInWords('2026-12-31T06:00')).toBe('31 декабря, 06:00')
    expect(termInWords('2027-01-08T06:00').replace(/\s/g, ' ')).toBe('8 января 2027 г., 06:00')
  })
})
