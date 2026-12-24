import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import HomePage from './HomePage.vue'
import { BUILT_IN, type Texts } from './texts'

const API = 'https://api.example.com'
const RU = BUILT_IN.ru as Texts
const ME = `GET ${API}/api/v1/me`
const LOGOUT = `POST ${API}/auth/logout`

type Answer = () => Response | Promise<Response>
const person = (name: string | null) => () => new Response(JSON.stringify({ first_name: name }))
const nobody = () => new Response('{}', { status: 401 })
const gone = () => new Response(null, { status: 204 })
const noNetwork = () => Promise.reject(new TypeError('Failed to fetch'))

let answers: Record<string, Answer>
let asked: [string, RequestInit][]
let page: VueWrapper | null

beforeEach(() => {
  answers = { [ME]: nobody, [LOGOUT]: gone }
  asked = []
  page = null
  vi.spyOn(console, 'error').mockImplementation(() => {})
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init: RequestInit) => {
      const call = `${init.method} ${url}`
      asked.push([call, init])
      return (answers[call] as Answer)()
    }),
  )
  window.history.replaceState(null, '', '/')
})
afterEach(() => {
  page?.unmount()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

async function open(address = '/'): Promise<VueWrapper> {
  window.history.replaceState(null, '', address)
  page = mount(HomePage, { props: { apiOrigin: API, texts: RU }, attachTo: document.body })
  await flushPromises()
  return page
}

function sees(name: string): string {
  return (page as VueWrapper).get(`[data-test="${name}"]`).text()
}

const calls = (call: string) => asked.filter(([each]) => each === call).length

// happy-dom's own event of the kind has no `persisted`.
const pageshow = (persisted: boolean) => Object.assign(new Event('pageshow'), { persisted })

async function comesBack(): Promise<void> {
  document.dispatchEvent(new Event('visibilitychange'))
  await flushPromises()
}

describe('test_probe_MX_5_the_cabinet_and_its_door', () => {
  it('is closed to nobody, whatever address it was opened by', async () => {
    for (const address of ['/', '/party/7', '/party/7?a=1', '/#x']) {
      const door = await open(address)
      expect(door.find('[data-test="cabinet"]').exists()).toBe(false)
      expect(door.get('[data-test="sign-in"]').attributes('href')).toBe(
        `${API}/auth/telegram/start`,
      )
      expect(sees('sign-in')).toBe('Войти через Telegram')
      expect(door.get('[data-test="door"]').text()).toContain(RU.sign_in_lead)
      expect(window.location.href.endsWith('/')).toBe(true)
      door.unmount()
    }
  })

  it('has the name, the way out and no parties', async () => {
    answers[ME] = person('Анна')
    const cabinet = await open()
    expect(cabinet.text()).toBe('АннаВыйти Вечеринок пока нет'.replace(' ', ''))
    expect(cabinet.find('[data-test="door"]').exists()).toBe(false)
  })

  it('asks with the cookie of the session, and past every cache', async () => {
    answers[ME] = person('Анна')
    const cabinet = await open()
    await cabinet.get('[data-test="sign-out"]').trigger('click')
    await flushPromises()
    expect(asked.map(([call]) => call)).toEqual([ME, LOGOUT])
    for (const [, init] of asked) {
      expect([init.credentials, init.cache]).toEqual(['include', 'no-store'])
      expect(init.signal).toBeInstanceOf(AbortSignal)
    }
  })

  it('shows neither before the API answers', async () => {
    let answer: (given: Response) => void = () => {}
    answers[ME] = () => new Promise((resolve) => (answer = resolve))
    const waiting = await open()
    expect(waiting.text()).toBe(RU.loading)
    answer(person('Анна')())
    await flushPromises()
    expect(sees('name')).toBe('Анна')
  })
})

describe('the name', () => {
  it.each([[null], ['<img src=x onerror=alert(1)>'], ['Щ'.repeat(256)], ['\u202Eanna']])(
    'is text and nothing else: %j',
    async (name) => {
      answers[ME] = person(name)
      const cabinet = await open()
      expect(cabinet.get('[data-test="name"] bdi').element.textContent).toBe(name ?? 'Ваш кабинет')
      expect(cabinet.find('img').exists()).toBe(false)
    },
  )
})

describe('a sign-in that ended with none', () => {
  it.each([
    ['again', 'Вход не завершён. Нажмите кнопку ещё раз.'],
    ['cancelled', 'Вы отменили вход. Можно попробовать снова.'],
    ['later', 'Сейчас войти не получается. Попробуйте через минуту.'],
    ['broken', 'Вход не работает, и это наша ошибка. Попробуйте позже.'],
    ['of-a-newer-api', 'Вход не работает, и это наша ошибка. Попробуйте позже.'],
    ['', 'Вход не работает, и это наша ошибка. Попробуйте позже.'],
    ['toString', 'Вход не работает, и это наша ошибка. Попробуйте позже.'],
  ])('is a sentence and the button again: %s', async (word, sentence) => {
    const door = await open(`/#login=${word}`)
    expect(sees('refusal')).toBe(sentence)
    expect(door.get('[data-test="refusal"]').attributes('role')).toBe('alert')
    expect(door.find('[data-test="sign-in"]').exists()).toBe(true)
    // once: the page loaded again does not say it
    expect(window.location.hash).toBe('')
    door.unmount()
    await open(window.location.pathname)
    expect((page as VueWrapper).find('[data-test="refusal"]').exists()).toBe(false)
  })

  it('does not matter to a person who is in', async () => {
    answers[ME] = person('Анна')
    await open('/#login=again')
    expect(sees('name')).toBe('Анна')
    expect(document.body.textContent).not.toContain(RU.sign_in_again)
  })
})

describe('the way out', () => {
  beforeEach(() => {
    answers[ME] = person('Анна')
  })

  it('leads to the door, with no word of an old refusal', async () => {
    const cabinet = await open('/#login=again')
    await cabinet.get('[data-test="sign-out"]').trigger('click')
    await flushPromises()
    expect(sees('door')).toContain(RU.sign_in_lead)
    expect(cabinet.text()).not.toContain('Анна')
  })

  it.each([
    ['no network', noNetwork],
    ['refused', () => new Response('{}', { status: 403 })],
    ['failed', () => new Response('{}', { status: 500 })],
  ])('that did not work is said, and can be tried again: %s', async (_name, answer) => {
    answers[LOGOUT] = answer
    const cabinet = await open()
    await cabinet.get('[data-test="sign-out"]').trigger('click')
    await flushPromises()
    expect(sees('stayed')).toBe('Не получилось выйти. Попробуйте ещё раз.')
    expect(sees('name')).toBe('Анна')
    let second: (given: Response) => void = () => {}
    answers[LOGOUT] = () => new Promise((resolve) => (second = resolve))
    await cabinet.get('[data-test="sign-out"]').trigger('click')
    expect(cabinet.find('[data-test="stayed"]').exists()).toBe(false)
    second(gone())
    await flushPromises()
    expect(cabinet.find('[data-test="door"]').exists()).toBe(true)
  })

  it('is asked once, however it is pressed', async () => {
    let answer: (given: Response) => void = () => {}
    answers[LOGOUT] = () => new Promise((resolve) => (answer = resolve))
    const cabinet = await open()
    const button = cabinet.get('[data-test="sign-out"]')
    await button.trigger('click')
    expect(button.attributes('disabled')).toBeDefined()
    await button.trigger('click')
    answer(gone())
    await flushPromises()
    expect(calls(LOGOUT)).toBe(1)
  })

  it('is not undone by an answer to an older question', async () => {
    const cabinet = await open()
    let late: (given: Response) => void = () => {}
    answers[ME] = () => new Promise((resolve) => (late = resolve))
    await comesBack()
    await cabinet.get('[data-test="sign-out"]').trigger('click')
    await flushPromises()
    late(person('Анна')())
    await flushPromises()
    expect(cabinet.find('[data-test="door"]').exists()).toBe(true)
  })
})

describe('a page left open', () => {
  it('closes when the person comes back signed out elsewhere, or out of term', async () => {
    answers[ME] = person('Анна')
    const cabinet = await open()
    answers[ME] = nobody
    vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('hidden')
    await comesBack()
    expect(calls(ME)).toBe(1)
    vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('visible')
    await comesBack()
    expect(cabinet.find('[data-test="door"]').exists()).toBe(true)
  })

  it('opens when the person has signed in in another tab', async () => {
    await open()
    answers[ME] = person('Анна')
    await comesBack()
    expect(sees('name')).toBe('Анна')
  })

  it.each([
    ['no network', noNetwork],
    ['a failure', () => new Response('{}', { status: 500 })],
  ])('stays the cabinet through %s', async (_name, answer) => {
    answers[ME] = person('Анна')
    await open()
    answers[ME] = answer
    await comesBack()
    expect(sees('name')).toBe('Анна')
  })

  it('shown again by "Back" does not show the cabinet before it asks', async () => {
    answers[ME] = person('Анна')
    const cabinet = await open()
    answers[ME] = nobody
    window.dispatchEvent(pageshow(false))
    await cabinet.vm.$nextTick()
    expect(sees('name')).toBe('Анна')
    window.dispatchEvent(pageshow(true))
    await cabinet.vm.$nextTick()
    expect(cabinet.text()).toBe(RU.loading)
    await flushPromises()
    expect(cabinet.find('[data-test="door"]').exists()).toBe(true)
  })

  it('asks nothing once it is closed', async () => {
    ;(await open()).unmount()
    await comesBack()
    window.dispatchEvent(pageshow(true))
    expect(calls(ME)).toBe(1)
  })
})

describe('an API that says nothing one can use', () => {
  it.each<[string, Answer]>([
    ['no network', noNetwork],
    ['a failure', () => new Response('{}', { status: 500 })],
    ['a refusal that is no 401', () => new Response('{}', { status: 403 })],
    ['not JSON', () => new Response('<html>')],
    ['null', () => new Response('null')],
    ['no name', () => new Response('{}')],
    ['a name that is no text', () => new Response('{"first_name":7}')],
  ])('is no door and no cabinet, but a way to try again: %s', async (_name, answer) => {
    answers[ME] = answer
    const failed = await open()
    expect(failed.get('[role="alert"]').text()).toBe(RU.load_failed)
    expect(failed.find('[data-test="sign-in"]').exists()).toBe(false)
    expect(console.error).toHaveBeenCalledOnce()
    answers[ME] = person('Анна')
    await failed.get('[data-test="retry"]').trigger('click')
    await flushPromises()
    expect(sees('name')).toBe('Анна')
  })
})
