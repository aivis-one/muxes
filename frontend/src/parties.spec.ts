import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { browserZone } from './clock'
import type { Party } from './parties'
import {
  AT,
  CHANGE,
  comesBack,
  CREATE,
  faulty,
  gone,
  ID,
  LIST,
  LOGOUT,
  ME,
  MUSIC,
  noNetwork,
  nobody,
  PARTY,
  person,
  READ,
  REMOVE,
  RU,
  says,
  settled,
  Stand,
  type Answer,
} from './standin'

let stand: Stand
beforeEach(() => {
  stand = new Stand()
})
afterEach(() => stand.close())

const at = () => window.location.pathname
const missing = says({ error: { class: 'not_found', message: 'Not found' } }, 404)
const conflict = says({ error: { class: 'conflict', message: 'x' } }, 409)
const failure = says({ error: { class: 'internal', message: 'x' } }, 500)
const NEW = '/parties/new'

const FORM = {
  name: 'Новый год',
  zone: 'Asia/Omsk',
  starts: '2026-12-31T22:00',
  ends: '2027-01-01T04:00',
}
async function fill(): Promise<void> {
  for (const [field, value] of Object.entries(FORM)) {
    await stand.enter(field, value)
  }
}

describe('test_probe_MX_6_the_page_of_a_party', () => {
  it('is made, changed and deleted', async () => {
    stand.answers[CREATE] = says(PARTY, 201)
    await stand.open()
    await stand.press('new-party')
    expect(at()).toBe(NEW)
    await fill()
    await stand.submit()
    const [, init] = stand.asked.find(([call]) => call === CREATE) ?? []
    expect(init?.headers).toEqual({ 'Content-Type': 'application/json' })
    const [sent] = stand.sent(CREATE)
    expect(sent).toEqual({ ...FORM, attempt: expect.stringMatching(/^[0-9a-f-]{36}$/) })
    expect(at()).toBe(AT)
    expect(stand.sees('party-name')).toBe('Новый год')
    expect(stand.sees('state')).toBe('upcoming')
    expect(stand.entered()).toEqual(FORM)

    stand.answers[CHANGE] = says({ ...PARTY, name: 'Старый год' })
    await stand.enter('name', 'Старый год')
    await stand.submit()
    expect(stand.sent(CHANGE)).toEqual([{ ...FORM, name: 'Старый год' }])
    expect(stand.sees('party-name')).toBe('Старый год')
    expect(stand.sees('saved')).toBe('saved')
    await stand.enter('name', 'x')
    expect(stand.has('saved')).toBe(false)

    stand.answers[REMOVE] = gone
    await stand.press('remove')
    expect(stand.calls(REMOVE)).toBe(0)
    expect(stand.sees('asking')).toContain(RU.remove_ask)
    await stand.press('remove-yes')
    expect(stand.calls(REMOVE)).toBe(1)
    expect(at()).toBe('/')
    expect(stand.sees('no-parties')).toBe('no_parties')
  })

  it.each([NEW, AT])(
    'says each fault at its field, and keeps what was entered: %s',
    async (path) => {
      const call = path === NEW ? CREATE : CHANGE
      const words = {
        name: ['too_long', 'name_too_long'],
        zone: ['unknown', 'zone_unknown'],
        starts: ['too_far', 'start_too_far'],
        ends: ['before_start', 'end_before_start'],
      }
      await stand.open(path)
      const entered = { ...FORM, name: 'Щ'.repeat(81) }
      await fill()
      await stand.enter('name', entered.name)
      for (const [field, [word, sentence]] of Object.entries(words)) {
        stand.answers[call] = faulty({ [field]: word })
        await stand.submit()
        expect(stand.sees(`fault-${field}`)).toBe(sentence)
        const input = stand.page?.get(`[name="${field}"]`)
        expect(input?.attributes('aria-invalid')).toBe('true')
        const tied = document.getElementById(input?.attributes('aria-describedby') ?? '')
        expect(tied?.textContent.trim()).toBe(sentence)
        expect(document.activeElement).toBe(input?.element)
        for (const other of Object.keys(words).filter((each) => each !== field)) {
          expect(stand.has(`fault-${other}`)).toBe(false)
        }
        expect(stand.entered()).toEqual(entered)
        expect(stand.has('wrong')).toBe(false)
      }
      expect(at()).toBe(path)
    },
  )

  it('is no party at an address that is not the person’s', async () => {
    stand.answers[READ] = missing
    await stand.open(AT)
    expect(stand.sees('missing')).toBe('party_missing')
    expect(stand.has('door')).toBe(false)
    expect(stand.page?.find('form').exists()).toBe(false)
    await stand.page?.get('a[href="/"]').trigger('click')
    await settled()
    expect(stand.has('parties')).toBe(true)
  })
})

describe('the words of a fault', () => {
  it.each([
    ['name', 'empty', 'name_empty'],
    ['starts', 'not_a_time', 'time_missing'],
    ['ends', 'not_a_time', 'time_missing'],
    ['starts', 'no_such_hour', RU.time_skipped],
    ['ends', 'no_such_hour', RU.time_skipped],
    ['ends', 'too_short', 'end_too_short'],
    ['ends', 'too_long', 'end_too_long'],
    ['ends', 'past', 'end_past'],
    ['name', 'of_a_newer_api', 'field_wrong'],
    ['name', 'constructor', 'field_wrong'],
  ])('%s: %s', async (field, word, sentence) => {
    stand.answers[CREATE] = faulty({ [field]: word })
    await stand.open(NEW)
    await stand.submit()
    expect(stand.sees(`fault-${field}`)).toBe(sentence)
  })

  it('all at once, the first in the hand', async () => {
    stand.answers[CREATE] = faulty({ ends: 'past', name: 'empty' })
    await stand.open(NEW)
    await stand.submit()
    expect([stand.has('fault-name'), stand.has('fault-ends')]).toEqual([true, true])
    expect((document.activeElement as HTMLInputElement).name).toBe('name')
  })

  it.each<[string, Answer]>([
    ['no fields', says({ error: { class: 'invalid', message: 'x' } }, 422)],
    ['none of ours', faulty({ color: 'empty' })],
    ['no words', faulty({ name: 7 })],
    ['null', says(null, 422)],
  ])('a refusal with %s is a failure of ours', async (_name, answer) => {
    stand.answers[CREATE] = answer
    await stand.open(NEW)
    await fill()
    await stand.submit()
    expect(stand.sees('wrong')).toBe(RU.save_failed)
    expect(stand.entered()).toEqual(FORM)
  })
})

describe('the list', () => {
  const party = (changed: Partial<Party>): Party => ({ ...PARTY, ...changed })

  it('has each party with its hours, its place and its state', async () => {
    vi.useFakeTimers({ toFake: ['Date'], now: new Date('2026-12-24T12:00:00Z') })
    const parties = [
      party({ name: '<img src=x>', state: 'live' }),
      party({ id: ID.replaceAll('1', '2'), state: 'ended', zone: 'Asia/Tbilisi' }),
    ]
    stand.answers[LIST] = says({ parties })
    const list = await stand.open()
    vi.useRealTimers()
    const rows = list.findAll('[data-test="party"]')
    expect(rows.map((row) => row.findAll('a, span').map((each) => each.text()))).toEqual([
      [
        '<img src=x>',
        'live',
        expect.stringMatching(/^31 декабря.* 22:00 — 1 января 2027.* 04:00$/),
        'city_omsk',
      ],
      ['Новый год', 'ended', expect.any(String), expect.any(String)],
    ])
    expect(list.find('img').exists()).toBe(false)
    expect(list.get('[data-test="party"] a').attributes('href')).toBe(AT)
    expect(stand.has('no-parties')).toBe(false)
  })

  it.each<[string, Answer]>([
    ['no network', noNetwork],
    ['a failure', failure],
    ['no list', says({})],
    ['a party of no form', says({ parties: [{ ...PARTY, state: 'x' }] })],
    ['a party without a name', says({ parties: [{ ...PARTY, name: undefined }] })],
    ['a party without its term', says({ parties: [{ ...PARTY, kept: undefined }] })],
  ])('can be asked for again: %s', async (_name, answer) => {
    stand.answers[LIST] = answer
    await stand.open()
    expect(stand.sees('parties-failed')).toContain(RU.parties_failed)
    expect(stand.has('no-parties')).toBe(false)
    stand.answers[LIST] = says({ parties: [PARTY] })
    await stand.press('retry-parties')
    expect(stand.sees('party')).toContain('Новый год')
  })

  it('is asked for anew when the person comes back, and stays through a failure', async () => {
    await stand.open()
    stand.answers[LIST] = says({ parties: [PARTY] })
    await comesBack()
    expect(stand.has('party')).toBe(true)
    stand.answers[LIST] = noNetwork
    await comesBack()
    expect(stand.has('party')).toBe(true)
    vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('hidden')
    const asked = stand.calls(LIST)
    await comesBack()
    expect(stand.calls(LIST)).toBe(asked)
  })
})

describe('a press of "Create"', () => {
  const attempts = () => stand.sent(CREATE).map((each) => each.attempt)

  it('sent again is the same press; a form changed is another', async () => {
    stand.answers[CREATE] = noNetwork
    await stand.open(NEW)
    await fill()
    await stand.submit()
    expect(stand.sees('wrong')).toBe(RU.save_failed)
    await stand.submit()
    await stand.open(NEW) // the page loaded again
    await stand.submit()
    await stand.enter('name', 'Другая')
    await stand.submit()
    const [first, second, third, fourth] = attempts()
    expect([second, third]).toEqual([first, first])
    expect(fourth).not.toBe(first)
  })

  it('made, the next party is another press and a clean form', async () => {
    stand.answers[CREATE] = says(PARTY, 201)
    for (let turn = 0; turn < 2; turn += 1) {
      await stand.open(NEW)
      expect(stand.entered()).toEqual({ name: '', zone: browserZone(), starts: '', ends: '' })
      await fill()
      await stand.submit()
      expect(at()).toBe(AT)
    }
    expect(new Set(attempts()).size).toBe(2)
  })

  it('is one however many times it is pressed', async () => {
    let answer: (given: Response) => void = () => {}
    stand.answers[CREATE] = () => new Promise((resolve) => (answer = resolve))
    const page = await stand.open(NEW)
    await fill()
    await stand.submit()
    expect(page.get('fieldset').attributes('disabled')).toBeDefined()
    await stand.submit()
    answer(says(PARTY, 201)())
    await settled()
    expect(stand.calls(CREATE)).toBe(1)
  })

  it('past the twentieth says so', async () => {
    stand.answers[CREATE] = conflict
    await stand.open(NEW)
    await fill()
    await stand.submit()
    expect(stand.sees('wrong')).toBe(RU.too_many)
    expect(stand.entered()).toEqual(FORM)
  })
})

describe('what is entered and not saved', () => {
  it.each([NEW, AT])('is there when the page is loaded again: %s', async (path) => {
    await stand.open(path)
    await stand.enter('name', 'Черновик')
    await stand.enter('starts', '2026-12-31T20:00')
    await stand.open(path)
    expect(stand.entered()).toMatchObject({ name: 'Черновик', starts: '2026-12-31T20:00' })
  })

  it.each([NEW, AT])('outlives a session that ended, and the way to Telegram: %s', async (path) => {
    stand.answers[path === NEW ? CREATE : CHANGE] = nobody
    await stand.open(path)
    await fill()
    await stand.enter('name', 'Черновик')
    await stand.submit()
    expect(stand.has('door')).toBe(true)
    expect(at()).toBe(path)
    await stand.press('sign-in')
    await stand.open('/')
    expect(at()).toBe(path)
    expect(stand.entered()).toEqual({ ...FORM, name: 'Черновик' })
  })

  it('is of its page alone', async () => {
    await stand.open(NEW)
    await stand.enter('name', 'Черновик')
    await stand.open(AT)
    expect(stand.entered().name).toBe('Новый год')
  })

  it('is not seen by another person, and is no more', async () => {
    await stand.open(NEW)
    await stand.enter('name', 'Анны')
    expect(window.sessionStorage.length).toBe(1)
    stand.answers[ME] = person('Борис', 'boris')
    await stand.open(NEW)
    expect(stand.entered().name).toBe('')
    expect(window.sessionStorage.length).toBe(0)
    stand.answers[ME] = person('Анна')
    await stand.open(NEW)
    expect(stand.entered().name).toBe('')
  })

  it('is gone with a sign-out', async () => {
    await stand.open(NEW)
    await stand.enter('name', 'Анны')
    await stand.press('sign-out')
    expect(stand.calls(LOGOUT)).toBe(1)
    expect(at()).toBe('/')
    expect(window.sessionStorage.length).toBe(0)
  })

  it('is gone once it is saved', async () => {
    stand.answers[CHANGE] = says({ ...PARTY, name: 'Старый год' })
    await stand.open(AT)
    await stand.enter('name', 'Старый год')
    await stand.submit()
    expect(window.sessionStorage.length).toBe(0)
    await stand.open(AT)
    expect(stand.entered().name).toBe('Новый год')
  })

  it.each(['{', '7', 'null', '{"name":7}'])('of no form is none: %s', async (kept) => {
    window.sessionStorage.setItem(`muxes.draft.anna.${NEW}`, kept)
    await stand.open(NEW)
    expect(stand.entered().name).toBe('')
  })

  it('is not kept by a browser that refuses, and the form works', async () => {
    vi.spyOn(window, 'sessionStorage', 'get').mockImplementation(() => {
      throw new Error('refused')
    })
    stand.answers[CREATE] = says(PARTY, 201)
    await stand.open(NEW)
    await fill()
    await stand.submit()
    expect(at()).toBe(AT)
  })
})

describe('a party that is there', () => {
  it('has a name that is text and nothing else', async () => {
    const name = '<img src=x onerror=alert(1)>'
    for (const state of ['upcoming', 'ended']) {
      stand.answers[READ] = says({ ...PARTY, name, state })
      const page = await stand.open(AT)
      expect(stand.sees('party-name')).toBe(name)
      expect(page.find('img').exists()).toBe(false)
    }
  })

  it('is changed after a network that blinked, what was entered in place', async () => {
    stand.answers[CHANGE] = noNetwork
    await stand.open(AT)
    await stand.enter('name', 'x')
    await stand.submit()
    expect(stand.sees('wrong')).toBe(RU.save_failed)
    expect(stand.entered().name).toBe('x')
    stand.answers[CHANGE] = says({ ...PARTY, name: 'x' })
    await stand.submit()
    expect(stand.has('wrong')).toBe(false)
    expect(stand.sees('party-name')).toBe('x')
  })

  it('deleted in another tab is no party when it is changed', async () => {
    stand.answers[CHANGE] = missing
    await stand.open(AT)
    await stand.enter('name', 'x')
    await stand.submit()
    expect(stand.sees('missing')).toBe('party_missing')
    expect(window.sessionStorage.length).toBe(0)
  })

  // Changed by MX-7: it was only read.
  it('that is over says how it may come again, and comes', async () => {
    stand.answers[READ] = says({ ...PARTY, state: 'ended' })
    await stand.open(AT)
    expect(stand.sees('over')).toBe('party_again')
    expect(stand.entered()).toEqual(FORM)
    stand.answers[CHANGE] = conflict
    await stand.enter('name', 'x')
    await stand.submit()
    expect(stand.sees('wrong')).toBe('too_many_again')
    expect(stand.entered().name).toBe('x')
    stand.answers[CHANGE] = says({ ...PARTY, name: 'x' })
    await stand.submit()
    expect(stand.has('over')).toBe(false)
    expect(stand.sees('state')).toBe('upcoming')
  })

  const CLOSED = { ...PARTY, state: 'closed' }

  it('whose music is gone is read and deleted, and not changed', async () => {
    stand.answers[READ] = says(CLOSED)
    await stand.open(AT)
    expect(stand.sees('state')).toBe('closed')
    expect(stand.sees('music-gone')).toBe('music_gone')
    expect(stand.sees('hours')).toMatch(/^31 декабря.* 22:00 — 1 января.* 04:00\s*city_omsk$/)
    expect([stand.has('submit'), stand.has('music'), stand.has('over')]).toEqual([
      false,
      false,
      false,
    ])
    expect(stand.calls(MUSIC)).toBe(0)
    expect(stand.has('remove')).toBe(true)
  })

  it('that has closed meanwhile says so instead of the change, and what was entered goes', async () => {
    stand.answers[READ] = says({ ...PARTY, state: 'ended' })
    await stand.open(AT)
    await stand.enter('name', 'x')
    stand.answers[CHANGE] = conflict
    stand.answers[READ] = says(CLOSED)
    await stand.submit()
    expect([stand.has('music-gone'), stand.has('submit'), stand.has('wrong')]).toEqual([
      true,
      false,
      false,
    ])
    stand.answers[READ] = says(PARTY)
    await stand.open(AT)
    expect(stand.entered().name).toBe(PARTY.name)
  })

  it('refused with nobody to ask why keeps what was entered', async () => {
    stand.answers[READ] = says({ ...PARTY, state: 'ended' })
    await stand.open(AT)
    await stand.enter('name', 'x')
    stand.answers[CHANGE] = conflict
    stand.answers[READ] = noNetwork
    await stand.submit()
    expect([stand.has('wrong'), stand.entered().name]).toEqual([true, 'x'])
  })

  it.each<[Party['state'], string]>([
    ['upcoming', RU.remove_ask],
    ['live', RU.remove_ask_live],
    ['ended', RU.remove_ask],
    ['closed', RU.remove_ask],
  ])('is deleted after a question: %s', async (state, question) => {
    stand.answers[READ] = says({ ...PARTY, state })
    stand.answers[REMOVE] = noNetwork
    await stand.open(AT)
    await stand.press('remove')
    expect(stand.page?.get('[data-test="asking"] p').text()).toBe(question)
    await stand.press('remove-no')
    expect(stand.has('asking')).toBe(false)
    expect(stand.calls(REMOVE)).toBe(0)
    await stand.press('remove')
    await stand.press('remove-yes')
    expect(stand.sees('wrong')).toBe(RU.remove_failed)
    expect(at()).toBe(AT)
    stand.answers[REMOVE] = missing // deleted elsewhere: what was wanted
    await stand.press('remove')
    await stand.press('remove-yes')
    expect(at()).toBe('/')
  })

  it.each<[string, Answer]>([
    ['no network', noNetwork],
    ['a failure', failure],
    ['no party', says({})],
  ])('can be asked for again: %s', async (_name, answer) => {
    stand.answers[READ] = answer
    await stand.open(AT)
    expect(stand.sees('party-failed')).toContain(RU.party_failed)
    stand.answers[READ] = says(PARTY)
    await stand.press('retry-party')
    expect(stand.sees('party-name')).toBe('Новый год')
  })

  it.each([
    ['the list', '/', LIST],
    ['a party', AT, READ],
  ])('nobody is in: the door, at the same address: %s', async (_name, path, call) => {
    stand.answers[call] = nobody
    await stand.open(path)
    expect(stand.has('door')).toBe(true)
    expect(at()).toBe(path)
  })
})

// MX-26: a page opened the day before did not know that the party had begun.
describe('a party that changes elsewhere', () => {
  const now = (given: Partial<Party>) => says({ ...PARTY, ...given })
  const question = () => stand.page?.get('[data-test="asking"] p').text()
  function later(call: string): (answer: Answer) => Promise<void> {
    let give: (answer: Response | Promise<Response>) => void = () => {}
    stand.answers[call] = () => new Promise((resolve) => (give = resolve))
    return async (answer) => {
      give(answer())
      await settled()
    }
  }
  const focus = async () => {
    window.dispatchEvent(new Event('focus'))
    await settled()
  }

  it.each([
    ['the tab', comesBack],
    ['the window', focus],
  ])('is as it is now for whoever comes back to %s', async (_name, back) => {
    await stand.open(AT)
    await stand.enter('name', 'Черновик')
    const music = stand.page?.get('[data-test="music"]').element
    for (const state of ['live', 'ended'] as const) {
      stand.answers[READ] = now({ state, name: 'Новое имя' })
      await back()
      expect([stand.sees('state'), stand.sees('party-name')]).toEqual([RU[state], 'Новое имя'])
      expect(stand.entered().name).toBe('Черновик')
      expect(stand.page?.get('[data-test="music"]').element).toBe(music)
    }
    stand.answers[READ] = now({ state: 'closed' })
    await back()
    expect(stand.has('music-gone')).toBe(true)
  })

  it('that begins as the tab is hidden is not asked about', async () => {
    await stand.open(AT)
    vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('hidden')
    await comesBack()
    expect(stand.calls(READ)).toBe(1)
  })

  it('is no more, or nobody is in: as when it is opened', async () => {
    await stand.open(AT)
    await stand.enter('name', 'Черновик')
    stand.answers[READ] = missing
    await comesBack()
    expect(stand.has('missing')).toBe(true)
    expect(window.sessionStorage.length).toBe(0)
    stand.answers[READ] = says(PARTY)
    await stand.open(AT)
    stand.answers[READ] = nobody
    await focus()
    expect(stand.has('door')).toBe(true)
  })

  it('stays what it was when the network blinked', async () => {
    await stand.open(AT)
    stand.answers[READ] = noNetwork
    await comesBack()
    expect([stand.sees('state'), stand.has('wrong')]).toEqual([RU.upcoming, false])
  })

  it('is not made old by an answer that was asked for before it was saved', async () => {
    stand.answers[CHANGE] = now({ name: 'Сохранённое' })
    await stand.open(AT)
    const late = later(READ)
    await comesBack()
    await stand.submit()
    await late(now({ name: 'Старое' }))
    expect(stand.sees('party-name')).toBe('Сохранённое')
    const saving = later(CHANGE)
    await stand.submit()
    await comesBack() // while it is being saved nothing is asked
    expect(stand.calls(READ)).toBe(2)
    await saving(now({ name: 'Второе' }))
    expect(stand.sees('party-name')).toBe('Второе')
  })

  it('an answer to a page that has gone changes nothing', async () => {
    await stand.open(AT)
    const late = later(READ)
    await comesBack()
    await stand.router?.push('/')
    await settled()
    await late(missing)
    expect(at()).toBe('/')
    expect(stand.has('missing')).toBe(false)
  })

  it('is asked about before the question, and a live one has its own', async () => {
    await stand.open(AT)
    const late = later(READ)
    await stand.press('remove')
    expect(stand.has('asking')).toBe(false)
    expect(stand.page?.get('[data-test="remove"]').attributes()).toHaveProperty('disabled')
    await comesBack() // and is asked about once
    expect(stand.calls(READ)).toBe(2)
    await late(now({ state: 'live' }))
    expect(question()).toBe(RU.remove_ask_live)
  })

  it('that has begun under the question is not deleted by the old one', async () => {
    stand.answers[REMOVE] = gone
    await stand.open(AT)
    await stand.press('remove')
    expect(question()).toBe(RU.remove_ask)
    stand.answers[READ] = now({ state: 'live' })
    await stand.press('remove-yes')
    expect([question(), stand.calls(REMOVE)]).toEqual([RU.remove_ask_live, 0])
    await stand.press('remove-yes')
    expect([at(), stand.calls(REMOVE)]).toEqual(['/', 1])
  })

  it('is not asked about with no network, and may be tried again', async () => {
    await stand.open(AT)
    stand.answers[READ] = noNetwork
    await stand.press('remove')
    expect([stand.has('asking'), stand.sees('wrong')]).toEqual([false, RU.remove_failed])
    stand.answers[READ] = says(PARTY)
    await stand.press('remove')
    expect([stand.has('asking'), stand.has('wrong')]).toEqual([true, false])
    stand.answers[READ] = noNetwork
    await stand.press('remove-yes')
    expect([stand.sees('wrong'), stand.calls(REMOVE)]).toEqual([RU.remove_failed, 0])
  })

  it('deleted in another tab meanwhile is no party', async () => {
    await stand.open(AT)
    stand.answers[READ] = missing
    await stand.press('remove')
    expect(stand.has('missing')).toBe(true)
    stand.answers[READ] = says(PARTY)
    await stand.open(AT)
    await stand.press('remove')
    stand.answers[READ] = missing
    await stand.press('remove-yes')
    expect([at(), stand.calls(REMOVE)]).toEqual(['/', 0])
  })

  it('saved while it is asked about is asked about again', async () => {
    stand.answers[CHANGE] = now({ name: 'Сохранённое' })
    await stand.open(AT)
    const late = later(READ)
    await stand.press('remove')
    await stand.submit()
    stand.answers[READ] = now({ name: 'Сохранённое', state: 'live' })
    await late(says(PARTY))
    expect([stand.sees('party-name'), question()]).toEqual(['Сохранённое', RU.remove_ask_live])
  })
})

describe('an address', () => {
  it.each(['/parties', '/parties/x', `${AT}/x`, '/parties/..%2F..%2Fme', AT.toUpperCase(), '/x'])(
    'the page does not know leads to the list: %s',
    async (address) => {
      await stand.open(address)
      expect(at()).toBe('/')
      expect(stand.asked.map(([call]) => call)).toEqual([ME, LIST])
    },
  )

  it('of another party is another page', async () => {
    const other = ID.replaceAll('1', '2')
    stand.answers[READ.replace(ID, other)] = says({ ...PARTY, id: other, name: 'Другая' })
    await stand.open(AT)
    await stand.router?.push(`/parties/${other}`)
    await settled()
    expect(stand.sees('party-name')).toBe('Другая')
    expect(stand.entered().name).toBe('Другая')
  })
})
