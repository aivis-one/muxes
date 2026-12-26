import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  AT,
  comesBack,
  DECIDE,
  noNetwork,
  offer,
  offers,
  OFFERS,
  PARTY,
  READ,
  RU,
  says,
  settled,
  Stand,
  TAKES,
} from './standin'
import type { Offer, Offers, Word } from './offers'

let stand: Stand
const visible = vi.fn<() => DocumentVisibilityState>()
beforeEach(() => {
  stand = new Stand()
  vi.useFakeTimers({
    toFake: ['setTimeout', 'clearTimeout', 'setInterval', 'clearInterval', 'Date'],
  })
  visible.mockReturnValue('visible')
  vi.spyOn(document, 'visibilityState', 'get').mockImplementation(visible)
})
afterEach(async () => {
  vi.useRealTimers()
  await stand.close()
})

const open = async (some: Offer[], given: Partial<Offers> = {}) => {
  stand.answers[OFFERS] = says(offers(some, given))
  await stand.open(AT)
}
const told = (word: Word, some: Offer[] = []) => says({ word, offers: offers(some) })
const pass = async (seconds: number) => {
  await vi.advanceTimersByTimeAsync(seconds * 1000)
  await settled()
}
const rows = () => (stand.page?.findAll('[data-test="offer"]') ?? []).map((each) => each.text())

describe('the tracks of the guests', () => {
  it('are shown with what is known of each, and asked for every three seconds', async () => {
    await open([])
    expect(stand.sees('offers-empty')).toBe(RU.offers_empty)
    stand.answers[OFFERS] = says(
      offers([
        offer('a', { artist: 'Группа' }),
        offer('b', { title: '', guest: '', seconds: null }),
      ]),
    )
    await pass(3)
    const [one, two] = rows()
    expect(one).toContain('Группа — a')
    expect(one).toContain('3:41')
    expect(one).toContain('offer_guest Анна')
    expect(two).toContain('untitled')
    expect(two).toContain('offer_guest guest_unnamed')
    visible.mockReturnValue('hidden')
    await comesBack()
    await pass(60)
    expect(stand.calls(OFFERS)).toBe(2)
  })

  it('test_probe_MX_16_hostile_words: are text, whatever is in them', async () => {
    const bad = '<img src=x onerror=alert(1)>'
    await open([offer('a', { title: bad, artist: bad, guest: '{guest}<b>' })])
    expect(rows()[0]).toContain(`${bad} — ${bad}`)
    expect(rows()[0]).toContain('{guest}<b>')
    expect(stand.page?.find('img').exists()).toBe(false)
  })

  it('are decided by one press, by the number of each', async () => {
    await open([offer('a'), offer('b')])
    stand.answers[`${DECIDE}/a`] = told('done', [offer('a', { coming: true }), offer('b')])
    await stand.press('yes')
    expect(stand.sent(`${DECIDE}/a`)).toEqual([{ yes: true }])
    expect(stand.sees('offer-said')).toBe(RU.offer_taken)
    expect(stand.sees('offer-why')).toBe(RU.offer_loading)
    stand.answers[`${DECIDE}/b`] = told('done')
    await stand.press('no') // that of the first is gone
    expect(stand.sent(`${DECIDE}/b`)).toEqual([{ yes: false }])
    expect(stand.sees('offer-said')).toBe(RU.offer_declined)
    expect(rows()).toEqual([])
  })

  it('say that it was decided in the chat meanwhile', async () => {
    await open([offer('a')])
    stand.answers[`${DECIDE}/a`] = told('passed')
    await stand.press('yes')
    expect(stand.sees('offer-said')).toBe(RU.offer_done)
  })

  it.each([
    ['again', 'offer_again'],
    ['too_many', 'offer_full 200'],
    ['no_room', 'offer_no_room'],
    ['no_disk', 'offer_no_disk'],
  ])('say why a yes came to nothing: %s', async (why, words) => {
    await open([offer('a', { why })])
    expect(stand.sees('offer-why')).toBe(words)
    expect(stand.has('yes')).toBe(true)
  })

  it('are asked for anew when a word had no answer, or the offer is gone', async () => {
    await open([offer('a')])
    stand.answers[`${DECIDE}/a`] = noNetwork
    await stand.press('yes')
    expect([stand.sees('offer-said'), stand.calls(OFFERS)]).toEqual([RU.offer_wrong, 2])
    stand.answers[`${DECIDE}/a`] = says({}, 404)
    stand.answers[OFFERS] = says(offers())
    await stand.press('yes')
    expect([rows(), stand.has('missing')]).toEqual([[], false])
  })

  it('stay when the net is gone for a while', async () => {
    await open([offer('a')])
    stand.answers[OFFERS] = noNetwork
    await pass(3)
    expect([stand.sees('offers-failed'), rows().length]).toEqual([RU.offers_failed, 1])
    stand.answers[OFFERS] = says(offers([offer('a')]))
    await pass(3)
    expect(stand.has('offers-failed')).toBe(false)
  })

  it('may be refused for a while, and taken again', async () => {
    await open([])
    stand.answers[TAKES] = says(offers([], { takes: false }))
    await stand.press('takes')
    expect(stand.sent(TAKES)).toEqual([{ takes: false }])
    expect([stand.sees('takes'), stand.sees('offers-stopped')]).toEqual([
      RU.offers_start,
      RU.offers_stopped,
    ])
    stand.answers[TAKES] = says(offers())
    await stand.press('takes')
    expect(stand.sent(TAKES)).toEqual([{ takes: false }, { takes: true }])
    expect(stand.has('offers-stopped')).toBe(false)
  })

  it.each([
    ['off', 'bot_off'],
    ['lost', 'bot_failed'],
  ] as const)('say how to let the bot write: it is %s', async (bot, words) => {
    await open([], { bot })
    expect(stand.sees('bot')).toContain(words)
    const link = stand.page?.get('[data-test="bot"] a').attributes('href')
    expect(link).toBe('https://t.example.com/bot?start=host')
  })

  it('say nothing of a bot that may write', async () => {
    await open([])
    expect(stand.has('bot')).toBe(false)
  })

  it('learn that the party is over', async () => {
    await open([offer('a')])
    stand.answers[`${DECIDE}/a`] = says({}, 409)
    await stand.press('yes')
    expect(stand.sees('state')).toBe(RU.ended)
    expect(stand.has('offers')).toBe(false)
  })

  it.each(['ended', 'closed'] as const)('are not there when the party is %s', async (state) => {
    stand.answers[READ] = says({ ...PARTY, state })
    await stand.open(AT)
    expect([stand.has('offers'), stand.calls(OFFERS)]).toEqual([false, 0])
  })

  it.each([null, {}, { ...offers(), link: 'javascript:x' }, { ...offers(), offers: [{ id: 1 }] }])(
    'of no form are no answer',
    async (raw) => {
      stand.answers[OFFERS] = says(raw)
      await stand.open(AT)
      expect(stand.sees('offers-failed')).toBe(RU.offers_failed)
    },
  )
})
