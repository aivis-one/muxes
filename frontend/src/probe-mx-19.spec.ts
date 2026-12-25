// Another person in the same tab; and a file that is held or not taken for a while.

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { HELD_MS } from './music'
import {
  AT,
  CHANGE,
  comesBack,
  CREATE,
  faulty,
  gone,
  LIST,
  ME,
  MUSIC,
  music,
  nobody,
  PARTY,
  person,
  READ,
  REMOVE,
  says,
  Sent,
  settled,
  Stand,
  STARTER,
  TAKE,
  track,
  type Answer,
} from './standin'

let stand: Stand
const NEW = '/parties/new'
const HERS = '22222222-2222-4222-8222-222222222222'
const placed = says({ id: 'place' }, 201)
const missing = says({ error: { class: 'not_found', message: 'x' } }, 404)
const drafts = () => Object.keys(window.sessionStorage).filter((key) => key.includes('draft'))
const at = () => window.location.pathname

beforeEach(() => {
  stand = new Stand()
  stand.answers[TAKE] = placed
})
afterEach(async () => {
  vi.useRealTimers()
  await stand.close()
})

async function choose(...names: string[]): Promise<void> {
  const input = stand.page?.get('[data-test="files"]').element as HTMLInputElement
  const value = names.map((name) => new File([name], name))
  Object.defineProperty(input, 'files', { value, configurable: true })
  input.dispatchEvent(new Event('change'))
  await rest()
}

async function rest(): Promise<void> {
  for (let turn = 0; turn < 5; turn += 1) {
    await new Promise((resolve) => setImmediate(resolve))
    await settled()
  }
}

// An answer that comes when the spec says.
function later(call: string): (answer: Answer) => Promise<void> {
  let give: (answer: Response | Promise<Response>) => void = () => {}
  stand.answers[call] = () => new Promise((resolve) => (give = resolve))
  return async (answer) => {
    give(answer())
    await rest()
  }
}

async function borisComes(how: 'visibilitychange' | 'focus' = 'visibilitychange'): Promise<void> {
  stand.answers[ME] = person('Борис', 'boris')
  if (how === 'focus') {
    window.dispatchEvent(new Event('focus'))
    await settled()
  } else {
    await comesBack()
  }
}

describe('another person in the tab', () => {
  it('probe MX-19: gets a page of their own, with nothing of the one before', async () => {
    stand.answers[MUSIC] = says(music([track('Песня Анны')]))
    await stand.open(AT)
    await stand.enter('name', 'Черновик Анны')
    expect(drafts()).toHaveLength(1)
    await choose('a.mp3')
    expect(Sent.all).toHaveLength(1)

    const reads = stand.calls(READ)
    stand.answers[READ] = missing
    await borisComes()
    expect(stand.sees('name')).toBe('Борис')
    expect(stand.has('missing')).toBe(true)
    expect(stand.page?.text()).not.toContain('Анн')
    expect(stand.page?.text()).not.toContain('a.mp3')
    expect(stand.calls(READ)).toBe(reads + 1)
    expect(Sent.all[0]?.aborted).toBe(true)
    expect(drafts()).toEqual([])
    expect(stand.calls(CHANGE)).toBe(0)
  })

  it('on the list sees their own', async () => {
    stand.answers[LIST] = says({ parties: [{ ...PARTY, name: 'Анны' }] })
    await stand.open('/')
    const late = later(LIST)
    await borisComes()
    expect(stand.has('party')).toBe(false)
    await late(says({ parties: [{ ...PARTY, name: 'Бориса' }] }))
    expect(stand.sees('party')).toContain('Бориса')
  })

  it('with a clean form of a new party', async () => {
    await stand.open(NEW)
    await stand.enter('name', 'Анны')
    await borisComes()
    expect(stand.entered().name).toBe('')
    await stand.enter('name', 'Бориса')
    expect(drafts()).toEqual([`muxes.draft.boris.${NEW}`])
  })

  it('is seen in a window that stood beside, too', async () => {
    await stand.open('/')
    await borisComes('focus')
    expect(stand.sees('name')).toBe('Борис')
    stand.page?.unmount()
    const asked = stand.calls(ME)
    window.dispatchEvent(new Event('focus'))
    await settled()
    expect(stand.calls(ME)).toBe(asked)
  })

  it('the same one finds the page as it was, what was entered and what goes', async () => {
    await stand.open(AT)
    await stand.enter('name', 'Черновик')
    await choose('a.mp3')
    const reads = stand.calls(READ)
    await comesBack()
    expect(stand.entered().name).toBe('Черновик')
    expect(stand.calls(READ)).toBe(reads)
    expect(Sent.all[0]?.aborted).toBe(false)
  })

  it('the same one after a sign-out has a page with no draft', async () => {
    await stand.open(NEW)
    await stand.enter('name', 'Черновик')
    await stand.press('sign-out')
    stand.answers[ME] = nobody
    await comesBack()
    expect(stand.has('door')).toBe(true)
    stand.answers[ME] = person('Анна')
    await comesBack()
    expect(stand.has('parties')).toBe(true)
    expect(drafts()).toEqual([])
  })
})

describe('a page that is closed writes nothing and leads nowhere', () => {
  it('a party made for the one before', async () => {
    await stand.open(NEW)
    const made = later(CREATE)
    await stand.submit()
    await borisComes()
    await stand.enter('name', 'Бориса')
    await made(says({ ...PARTY, id: HERS }, 201))
    expect(at()).toBe(NEW)
    expect(stand.entered().name).toBe('Бориса')
    expect(drafts()).toHaveLength(1)
  })

  it('a party deleted by the one before', async () => {
    await stand.open(AT)
    const deleted = later(REMOVE)
    await stand.press('remove')
    await stand.press('remove-yes')
    stand.answers[READ] = missing
    await borisComes()
    await deleted(gone)
    expect(at()).toBe(AT)
  })

  it.each<[string, Answer]>([
    ['done', says(PARTY)],
    ['gone', missing],
  ])('a change of the same person who has left the page: %s', async (_, answer) => {
    await stand.open(AT)
    await stand.enter('name', 'Черновик')
    const changed = later(CHANGE)
    await stand.submit()
    await stand.router?.push('/')
    await settled()
    await changed(answer)
    expect(drafts()).toHaveLength(1)
    expect(at()).toBe('/')
  })

  it('a refused change asks no more of a party', async () => {
    await stand.open(AT)
    const changed = later(CHANGE)
    await stand.submit()
    await stand.router?.push('/')
    const reads = stand.calls(READ)
    await changed(says({ error: { class: 'conflict', message: 'x' } }, 409))
    expect(stand.calls(READ)).toBe(reads)
  })

  it.each(['screen-open', 'screen-copy'])('a link to the screen: %s', async (button) => {
    const [replace, close, writeText] = [vi.fn(), vi.fn(), vi.fn()]
    const tab = { location: { replace }, close } as unknown as Window
    vi.spyOn(window, 'open').mockReturnValue(tab)
    vi.stubGlobal('navigator', { ...navigator, clipboard: { writeText } })
    await stand.open(AT)
    const given = later(`${CHANGE.replace('PUT', 'POST')}/screens`)
    await stand.press(button)
    stand.answers[READ] = missing
    await borisComes()
    await given(says({ token: 'an-invented-pass' }, 201))
    expect([replace, writeText].map((each) => each.mock.calls.length)).toEqual([0, 0])
    expect(close).toHaveBeenCalledTimes(button === 'screen-open' ? 1 : 0)
  })

  it('nor of why it was refused, once that is known', async () => {
    await stand.open(AT)
    await stand.enter('name', 'Черновик')
    stand.answers[CHANGE] = says({ error: { class: 'conflict', message: 'x' } }, 409)
    const why = later(READ)
    await stand.submit()
    await stand.router?.push('/')
    await why(says({ ...PARTY, state: 'closed' }))
    expect(drafts()).toHaveLength(1)
  })

  it('a list read after the page was left asks for no other', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    const read = later(MUSIC)
    await stand.open(AT)
    await stand.router?.push('/')
    await read(says(music([track('1', { verdict: null })])))
    await vi.advanceTimersByTimeAsync(60_000)
    await rest()
    expect(stand.calls(MUSIC)).toBe(1)
  })

  it('a party read after the page was left', async () => {
    window.sessionStorage.setItem(`muxes.draft.anna.${AT}`, '{"name":"Черновик"}')
    const read = later(READ)
    await stand.open(AT)
    await stand.router?.push('/')
    await read(missing)
    expect(drafts()).toHaveLength(1)
  })

  it.each([
    ['the starter set', STARTER, 'take-starter', says({ added: 1, lacked: 0 })],
    ['a track removed', `${REMOVE}/tracks/1`, 'track-remove', gone as Answer],
  ])('%s', async (_, call, button, answer) => {
    stand.answers[MUSIC] = says(music([track('1')], { starter: 3 }))
    await stand.open(AT)
    const done = later(call)
    await stand.press(button)
    await stand.router?.push('/')
    const asked = stand.calls(MUSIC)
    await done(answer)
    expect(stand.calls(MUSIC)).toBe(asked)
  })
})

describe('a file', () => {
  const said = () =>
    (stand.page?.findAll('[data-test="upload"]') ?? []).map((each) => [
      each.get('bdi').text(),
      each.get('[data-test="said"]').text(),
    ])
  const HELD = 'Ждёт: разом загружаются 8 файлов'

  const pass = async (ms: number) => {
    await vi.advanceTimersByTimeAsync(ms)
    await rest()
  }

  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
  })

  it('past the eighth is held, and goes by itself when there is a place', async () => {
    stand.answers[TAKE] = faulty({ file: 'at_once' })
    await stand.open(AT)
    await choose('a', 'b', 'c')
    expect(said()).toEqual([
      ['a', HELD],
      ['b', HELD],
      ['c', 'Ждёт очереди'],
    ])
    expect(stand.has('again')).toBe(false)
    const asked = stand.calls(TAKE)
    expect(asked).toBe(2) // the third would hear the same
    await pass(HELD_MS - 1)
    expect(stand.calls(TAKE)).toBe(asked)
    stand.answers[TAKE] = placed
    await pass(1)
    expect(Sent.all.map((each) => (each.body as File).name)).toEqual(['a', 'b'])
    await Sent.all[0]?.back(200, track('a'))
    await rest()
    expect(Sent.all.map((each) => (each.body as File).name)).toEqual(['a', 'b', 'c'])
    expect(HELD_MS).toBe(5000)
  })

  it('refused so with its place in hand is held as well', async () => {
    await stand.open(AT)
    await choose('a')
    await Sent.all[0]?.back(422, {
      error: { class: 'invalid', message: 'x', fields: { file: 'at_once' } },
    })
    expect(said()).toEqual([['a', HELD]])
    await pass(HELD_MS)
    expect(Sent.all).toHaveLength(2)
  })

  it('that is held may be cancelled, and is asked about when the page is left', async () => {
    const asks = vi.fn(() => true)
    vi.stubGlobal('confirm', asks)
    stand.answers[TAKE] = faulty({ file: 'at_once' })
    await stand.open(AT)
    await choose('a', 'b')
    await stand.press('drop')
    expect(said()).toEqual([['b', HELD]])
    await stand.router?.push('/')
    expect(asks).toHaveBeenCalledTimes(1)
    const asked = stand.calls(TAKE)
    await pass(HELD_MS)
    expect(stand.calls(TAKE)).toBe(asked)
  })

  it('that is held is refused with the rest by a party that is over', async () => {
    const over = later(TAKE)
    await stand.open(AT)
    await choose('a')
    stand.answers[TAKE] = faulty({ file: 'at_once' })
    await choose('b')
    expect(said()[1]).toEqual(['b', HELD])
    await over(says({ error: { class: 'conflict', message: 'x' } }, 409))
    const OVER = 'Вечеринка кончилась, добавить музыку нельзя.'
    expect(said()).toEqual([
      ['a', OVER],
      ['b', OVER],
    ])
    const asked = stand.calls(TAKE)
    await pass(HELD_MS)
    expect(stand.calls(TAKE)).toBe(asked)
  })

  it('there is no disk for says so, and may be tried again', async () => {
    stand.answers[TAKE] = faulty({ file: 'no_disk' })
    await stand.open(AT)
    await choose('a')
    expect(said()).toEqual([
      ['a', 'На сервере кончается место, новые файлы пока не принимаются. Попробуйте позже.'],
    ])
    stand.answers[TAKE] = placed
    await stand.press('again')
    await rest()
    expect(Sent.all).toHaveLength(1)
  })

  it('that waits too long to be measured is said to be late', async () => {
    const waits = { verdict: null }
    stand.answers[MUSIC] = says(music([track('1', { ...waits, late: true }), track('2', waits)]))
    await stand.open(AT)
    expect(stand.page?.findAll('[data-test="waits"]').map((each) => each.text())).toEqual([
      'Готовим дольше обычного. Можно удалить трек и загрузить его ещё раз.',
      'Готовим…',
    ])
    stand.answers[MUSIC] = says(music([{ ...track('1'), late: undefined as never }]))
    await stand.open(AT)
    expect(stand.has('music-failed')).toBe(true)
  })
})
