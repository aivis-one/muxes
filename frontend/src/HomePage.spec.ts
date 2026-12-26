import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  API,
  AT,
  comesBack,
  gone,
  LIST,
  LOGOUT,
  ME,
  noNetwork,
  nobody,
  person,
  RU,
  settled,
  Stand,
  type Answer,
} from './standin'

let stand: Stand

beforeEach(() => {
  stand = new Stand()
  stand.answers[ME] = nobody
})
afterEach(() => stand.close())

const open = (address?: string) => stand.open(address)

// happy-dom's own event of the kind has no `persisted`.
const pageshow = (persisted: boolean) => Object.assign(new Event('pageshow'), { persisted })

describe('test_probe_MX_5_the_cabinet_and_its_door', () => {
  it('is closed to nobody, whatever address it was opened by', async () => {
    for (const address of ['/', AT, '/parties/new', '/party/7', '/party/7?a=1', '/#x']) {
      const door = await open(address)
      expect(door.find('[data-test="cabinet"]').exists()).toBe(false)
      expect(door.get('[data-test="sign-in"]').attributes('href')).toBe(
        `${API}/auth/telegram/start`,
      )
      expect(stand.sees('sign-in')).toBe('sign_in')
      expect(door.get('[data-test="door"]').text()).toContain(RU.sign_in_lead)
      expect(stand.asked.map(([call]) => call)).toEqual([ME])
      stand.asked = []
    }
  })

  it('has the name, the way out and no parties', async () => {
    stand.answers[ME] = person('Анна')
    const cabinet = await open()
    expect(stand.sees('cabinet')).toBe('Аннаsign_outno_partiesnew_party')
    expect(cabinet.find('[data-test="door"]').exists()).toBe(false)
  })

  it('asks with the cookie of the session, and past every cache', async () => {
    stand.answers[ME] = person('Анна')
    const cabinet = await open()
    await cabinet.get('[data-test="sign-out"]').trigger('click')
    await settled()
    expect(stand.asked.map(([call]) => call)).toEqual([ME, LIST, LOGOUT])
    for (const [, init] of stand.asked) {
      expect([init.credentials, init.cache]).toEqual(['include', 'no-store'])
      expect(init.signal).toBeInstanceOf(AbortSignal)
    }
  })

  it('shows neither before the API answers', async () => {
    let answer: (given: Response) => void = () => {}
    stand.answers[ME] = () => new Promise((resolve) => (answer = resolve))
    const waiting = await open()
    expect(waiting.text()).toBe(RU.loading)
    answer(person('Анна')())
    await settled()
    expect(stand.sees('name')).toBe('Анна')
  })
})

describe('the name', () => {
  it.each([[null], ['<img src=x onerror=alert(1)>'], ['Щ'.repeat(256)], ['\u202Eanna']])(
    'is text and nothing else: %j',
    async (name) => {
      stand.answers[ME] = person(name)
      const cabinet = await open()
      expect(cabinet.get('[data-test="name"] bdi').element.textContent).toBe(name ?? 'cabinet')
      expect(cabinet.find('img').exists()).toBe(false)
    },
  )
})

describe('a sign-in that ended with none', () => {
  it.each([
    ['again', 'sign_in_again'],
    ['cancelled', 'sign_in_cancelled'],
    ['later', 'sign_in_later'],
    ['broken', 'sign_in_broken'],
    ['of-a-newer-api', 'sign_in_broken'],
    ['', 'sign_in_broken'],
    ['toString', 'sign_in_broken'],
  ])('is a sentence and the button again: %s', async (word, sentence) => {
    const door = await open(`/#login=${word}`)
    expect(stand.sees('refusal')).toBe(sentence)
    expect(door.get('[data-test="refusal"]').attributes('role')).toBe('alert')
    expect(door.find('[data-test="sign-in"]').exists()).toBe(true)
    // once: the page loaded again does not say it
    expect(window.location.hash).toBe('')
    await open(window.location.pathname)
    expect(stand.has('refusal')).toBe(false)
  })

  it('does not matter to a person who is in', async () => {
    stand.answers[ME] = person('Анна')
    await open('/#login=again')
    expect(stand.sees('name')).toBe('Анна')
    expect(document.body.textContent).not.toContain(RU.sign_in_again)
  })
})

describe('the way out', () => {
  beforeEach(() => {
    stand.answers[ME] = person('Анна')
  })

  it('leads to the door, with no word of an old refusal', async () => {
    const cabinet = await open('/#login=again')
    await cabinet.get('[data-test="sign-out"]').trigger('click')
    await settled()
    expect(stand.sees('door')).toContain(RU.sign_in_lead)
    expect(cabinet.text()).not.toContain('Анна')
  })

  it.each([
    ['no network', noNetwork],
    ['refused', () => new Response('{}', { status: 403 })],
    ['failed', () => new Response('{}', { status: 500 })],
  ])('that did not work is said, and can be tried again: %s', async (_name, answer) => {
    stand.answers[LOGOUT] = answer
    const cabinet = await open()
    await cabinet.get('[data-test="sign-out"]').trigger('click')
    await settled()
    expect(stand.sees('stayed')).toBe('sign_out_failed')
    expect(stand.sees('name')).toBe('Анна')
    let second: (given: Response) => void = () => {}
    stand.answers[LOGOUT] = () => new Promise((resolve) => (second = resolve))
    await cabinet.get('[data-test="sign-out"]').trigger('click')
    expect(cabinet.find('[data-test="stayed"]').exists()).toBe(false)
    second(gone())
    await settled()
    expect(cabinet.find('[data-test="door"]').exists()).toBe(true)
  })

  it('is asked once, however it is pressed', async () => {
    let answer: (given: Response) => void = () => {}
    stand.answers[LOGOUT] = () => new Promise((resolve) => (answer = resolve))
    const cabinet = await open()
    const button = cabinet.get('[data-test="sign-out"]')
    await button.trigger('click')
    expect(button.attributes('disabled')).toBeDefined()
    await button.trigger('click')
    answer(gone())
    await settled()
    expect(stand.calls(LOGOUT)).toBe(1)
  })

  it('is not undone by an answer to an older question', async () => {
    const cabinet = await open()
    let late: (given: Response) => void = () => {}
    stand.answers[ME] = () => new Promise((resolve) => (late = resolve))
    await comesBack()
    await cabinet.get('[data-test="sign-out"]').trigger('click')
    await settled()
    late(person('Анна')())
    await settled()
    expect(cabinet.find('[data-test="door"]').exists()).toBe(true)
  })
})

describe('a page left open', () => {
  it('closes when the person comes back signed out elsewhere, or out of term', async () => {
    stand.answers[ME] = person('Анна')
    const cabinet = await open()
    stand.answers[ME] = nobody
    vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('hidden')
    await comesBack()
    expect(stand.calls(ME)).toBe(1)
    vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('visible')
    await comesBack()
    expect(cabinet.find('[data-test="door"]').exists()).toBe(true)
  })

  it('opens when the person has signed in in another tab', async () => {
    await open()
    stand.answers[ME] = person('Анна')
    await comesBack()
    expect(stand.sees('name')).toBe('Анна')
  })

  it.each([
    ['no network', noNetwork],
    ['a failure', () => new Response('{}', { status: 500 })],
  ])('stays the cabinet through %s', async (_name, answer) => {
    stand.answers[ME] = person('Анна')
    await open()
    stand.answers[ME] = answer
    await comesBack()
    expect(stand.sees('name')).toBe('Анна')
  })

  it('shown again by "Back" does not show the cabinet before it asks', async () => {
    stand.answers[ME] = person('Анна')
    const cabinet = await open()
    stand.answers[ME] = nobody
    window.dispatchEvent(pageshow(false))
    await cabinet.vm.$nextTick()
    expect(stand.sees('name')).toBe('Анна')
    window.dispatchEvent(pageshow(true))
    await cabinet.vm.$nextTick()
    expect(cabinet.text()).toBe(RU.loading)
    await settled()
    expect(cabinet.find('[data-test="door"]').exists()).toBe(true)
  })

  it('asks nothing once it is closed', async () => {
    ;(await open()).unmount()
    stand.page = null
    await comesBack()
    window.dispatchEvent(pageshow(true))
    expect(stand.calls(ME)).toBe(1)
  })
})

// MX-26: whoever has signed in in another tab has done with the address and the refusal.
describe('a sign-in that came by another way', () => {
  it('takes the word of the refusal away for good', async () => {
    await open('/#login=cancelled')
    expect(stand.has('refusal')).toBe(true)
    stand.answers[ME] = person('Анна')
    await comesBack()
    expect(stand.sees('name')).toBe('Анна')
    stand.answers[ME] = nobody
    await comesBack()
    expect([stand.has('door'), stand.has('refusal')]).toEqual([true, false])
  })

  it('has used the address, and leads nowhere later', async () => {
    await open(AT)
    window.sessionStorage.setItem('muxes.back', AT) // "Sign in" was pressed
    stand.answers[ME] = person('Анна')
    await comesBack()
    expect(window.location.pathname).toBe(AT)
    await stand.router?.push('/')
    await settled()
    await comesBack()
    expect(window.location.pathname).toBe('/')
    expect(stand.has('parties')).toBe(true)
  })
})

describe('the way to Telegram and back', () => {
  // The API brings everybody to `/`; the tab remembers where they were.
  it('leads to the page the person was at', async () => {
    await open(AT)
    await stand.press('sign-in')
    stand.answers[ME] = person('Анна')
    await open('/')
    expect(window.location.pathname).toBe(AT)
    expect(stand.sees('party-name')).toBe('Новый год')
    // once: the list is the list after it
    await open('/')
    expect(stand.has('parties')).toBe(true)
    expect(window.location.pathname).toBe('/')
  })

  it('remembers it through a sign-in that ended with none', async () => {
    await open(AT)
    await stand.press('sign-in')
    await open('/#login=cancelled')
    await stand.press('sign-in')
    stand.answers[ME] = person('Анна')
    await open('/')
    expect(window.location.pathname).toBe(AT)
  })

  it.each(['https://evil.test/', '//evil.test/', '/no/such', 'javascript:alert(1)', ''])(
    'opens no address but its own: %j',
    async (address) => {
      window.sessionStorage.setItem('muxes.back', address)
      stand.answers[ME] = person('Анна')
      await open('/')
      expect(window.location.pathname).toBe('/')
      expect(window.location.host).not.toContain('evil')
      expect(stand.has('parties')).toBe(true)
    },
  )

  it('does without when the browser keeps nothing', async () => {
    vi.spyOn(window, 'sessionStorage', 'get').mockImplementation(() => {
      throw new Error('refused')
    })
    await open(AT)
    await stand.press('sign-in')
    stand.answers[ME] = person('Анна')
    await open('/')
    expect(stand.has('parties')).toBe(true)
  })
})

describe('an API that says nothing one can use', () => {
  it.each<[string, Answer]>([
    ['no network', noNetwork],
    ['a failure', () => new Response('{}', { status: 500 })],
    ['a refusal that is no 401', () => new Response('{}', { status: 403 })],
    ['not JSON', () => new Response('<html>')],
    ['null', () => new Response('null')],
    ['no name', () => new Response('{"id":"anna"}')],
    ['a name that is no text', () => new Response('{"id":"anna","first_name":7}')],
    ['no id', () => new Response('{"first_name":"Анна"}')],
  ])('is no door and no cabinet, but a way to try again: %s', async (_name, answer) => {
    stand.answers[ME] = answer
    const failed = await open()
    expect(failed.get('[role="alert"]').text()).toBe(RU.load_failed)
    expect(failed.find('[data-test="sign-in"]').exists()).toBe(false)
    expect(console.error).toHaveBeenCalledOnce()
    stand.answers[ME] = person('Анна')
    await failed.get('[data-test="retry"]').trigger('click')
    await settled()
    expect(stand.sees('name')).toBe('Анна')
  })
})
