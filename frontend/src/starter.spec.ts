import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import {
  API,
  AT,
  ID,
  MUSIC,
  music,
  noNetwork,
  nobody,
  PARTY,
  READ,
  RU,
  says,
  settled,
  STARTER,
  Stand,
  track,
  type Answer,
} from './standin'

const ORIGIN = {
  source: 'https://music.example.test/1',
  license: 'CC BY 4.0',
  license_url: 'https://license.example.test/by',
}
const given = (added: number, lacked = 0) => says({ added, lacked })
const error = (kind: string, status: number) =>
  says({ error: { class: kind, message: 'x' } }, status)

let stand: Stand
beforeEach(() => {
  stand = new Stand()
})
afterEach(() => stand.close())

const titles = () =>
  (stand.page?.findAll('[data-test="track"]') ?? []).map((each) => each.get('bdi').text())

describe('the starter set', () => {
  it('is not spoken of where there is none', async () => {
    await stand.open(AT)
    expect([stand.has('starter'), stand.has('add-music')]).toEqual([false, true])
  })

  it('comes by one press, and is said to be taken', async () => {
    stand.answers[MUSIC] = says(music([], { starter: 2 }))
    await stand.open(AT)
    expect(stand.sees('take-starter')).toBe('Взять стартовый набор')
    expect(stand.sees('starter')).toContain('Ещё не взято треков: 2.')
    let answer: (response: Response) => void = () => {}
    stand.answers[STARTER] = () => new Promise((resolve) => (answer = resolve))
    await stand.press('take-starter')
    const button = stand.page?.get('[data-test="take-starter"]').element as HTMLButtonElement
    expect(button.disabled).toBe(true)
    stand.answers[MUSIC] = says(music([track('1'), track('2')], { starter: 0 }))
    answer(given(2)() as Response)
    await settled()
    expect(titles()).toEqual(['1', '2'])
    expect([stand.has('take-starter'), stand.sees('starter-taken')]).toEqual([
      false,
      'Стартовый набор взят.',
    ])
    expect([stand.has('starter-lacked'), stand.calls(STARTER)]).toEqual([false, 1])
  })

  it('says how many found no place, until there is one', async () => {
    stand.answers[MUSIC] = says(music([track('1')], { starter: 20 }))
    stand.answers[STARTER] = given(20, 20)
    await stand.open(AT)
    await stand.press('take-starter')
    expect(stand.sees('starter-lacked')).toBe(
      'Не хватило мест, не добавлено треков: 20. На вечеринке может быть 200.',
    )
    expect(stand.has('take-starter')).toBe(true)
    stand.answers[`DELETE ${API}/api/v1/parties/${ID}/tracks/1`] = () =>
      new Response(null, { status: 204 })
    await stand.press('track-remove')
    expect(stand.has('starter-lacked')).toBe(false)
  })

  it('taken elsewhere, or gone, is what the list says', async () => {
    stand.answers[MUSIC] = says(music([], { starter: 1 }))
    stand.answers[STARTER] = given(0)
    await stand.open(AT)
    stand.answers[MUSIC] = says(music())
    await stand.press('take-starter')
    expect(stand.has('starter')).toBe(false)
  })

  it.each<[string, Answer]>([
    ['no network', noNetwork],
    ['a failure', says({}, 500)],
    ['no numbers', says({ added: '1', lacked: 0 })],
    ['null', says(null)],
  ])('that did not come may be asked for again: %s', async (_name, answer) => {
    stand.answers[MUSIC] = says(music([], { starter: 1 }))
    stand.answers[STARTER] = answer
    await stand.open(AT)
    await stand.press('take-starter')
    expect(stand.sees('starter-failed')).toBe(RU.starter_failed)
    stand.answers[STARTER] = given(1)
    await stand.press('take-starter')
    expect([stand.has('starter-failed'), stand.calls(MUSIC)]).toEqual([false, 2])
  })

  it('of a party that is over is not offered', async () => {
    stand.answers[MUSIC] = says(music([], { starter: 1 }))
    stand.answers[STARTER] = error('conflict', 409)
    await stand.open(AT)
    await stand.press('take-starter') // it ended while the page was open
    expect([stand.sees('state'), stand.has('starter')]).toEqual(['Кончилась', false])
    stand.answers[READ] = says({ ...PARTY, state: 'ended' })
    await stand.open(AT)
    expect(stand.has('starter')).toBe(false)
  })

  it.each<[string, Answer, string]>([
    ['the party is gone', error('not_found', 404), 'missing'],
    ['the session is out', nobody, 'door'],
  ])('%s', async (_name, answer, sees) => {
    stand.answers[MUSIC] = says(music([], { starter: 1 }))
    stand.answers[STARTER] = answer
    await stand.open(AT)
    await stand.press('take-starter')
    expect(stand.has(sees)).toBe(true)
  })
})

describe('a track of the set', () => {
  it('has its source and its license, as text and as links that tell nothing', async () => {
    const license = '<img src=x onerror=alert(1)>'
    stand.answers[MUSIC] = says(
      music([track('1', { origin: { ...ORIGIN, license } }), track('2')], { starter: 0 }),
    )
    const page = await stand.open(AT)
    const rows = page.findAll('[data-test="track"]')
    const links = rows[0]?.findAll('a') ?? []
    expect(links.map((each) => [each.text(), each.attributes('href')])).toEqual([
      ['Источник', ORIGIN.source],
      [license, ORIGIN.license_url],
    ])
    for (const each of links) {
      expect(each.attributes('rel')).toBe('noopener noreferrer')
      expect(each.attributes('target')).toBe('origin') // a tab of its own
    }
    expect(links[1]?.attributes('aria-label')).toBe(`Лицензия: ${license}`)
    expect(page.find('img').exists()).toBe(false)
    expect(rows[1]?.find('a').exists()).toBe(false)
    expect(rows[0]?.find('[data-test="track-remove"]').exists()).toBe(true)
  })

  it.each([
    ['its source', { source: 'javascript:alert(1)' }],
    ['its license', { license_url: 'http://license.example.test/' }],
  ])('with another address than https is no music: %s', async (_name, changed) => {
    stand.answers[MUSIC] = says(music([track('1', { origin: { ...ORIGIN, ...changed } })]))
    await stand.open(AT)
    expect(stand.has('music-failed')).toBe(true)
  })
})
