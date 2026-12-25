import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { secondOf, type Remote, type Word } from './remote'
import {
  AT,
  comesBack,
  noNetwork,
  nobody,
  PARTY,
  READ,
  remote,
  REMOTE,
  RU,
  says,
  settled,
  Stand,
  TELL,
  turn,
  type Answer,
} from './standin'

const SKIP = `POST ${TELL}/skip`
const SHUFFLE = `POST ${TELL}/shuffle`
const LOOK = `PUT ${TELL}/look`
const REHEARSE = `POST ${TELL}/rehearse`
const PRESS = '22222222-2222-4222-8222-222222222222'

const told = (word: Word, given: Partial<Remote> = {}) => says({ word, remote: remote(given) })
const error = (kind: string, status: number) =>
  says({ error: { class: kind, message: 'x' } }, status)
const sounding = (track = 'a', second = 61, ago: number | null = 0) => ({
  ...turn(track),
  second,
  ago,
})
const PLAYS = { playing: sounding(), next: [turn('b'), turn('c'), turn('d')] }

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

const pass = async (seconds: number) => {
  await vi.advanceTimersByTimeAsync(seconds * 1000)
  await settled()
}
const open = async (given: Partial<Remote> = {}) => {
  stand.answers[REMOTE] = says(remote(given))
  await stand.open(AT)
}
const off = (name: string) =>
  (stand.page?.get(`[data-test="${name}"]`).element as HTMLButtonElement).disabled
const press = async (group: string, text: string) => {
  const buttons = stand.page?.findAll(`[data-test="${group}"] button`) ?? []
  await buttons.find((each) => each.text() === text)?.trigger('click')
  await settled()
}
const pressed = (group: string) =>
  (stand.page?.findAll(`[data-test="${group}"] [aria-pressed="true"]`) ?? []).map((each) =>
    each.text(),
  )
const next = () =>
  (stand.page?.findAll('[data-test="next"] li') ?? []).map((each) => each.get('bdi').text())

describe('what plays', () => {
  it('is shown with its time and the three after it, above the form', async () => {
    const page = await stand.open(AT)
    expect(stand.sees('quiet')).toBe('remote_quiet')
    stand.answers[REMOTE] = says(remote({ ...PLAYS, playing: { ...sounding(), artist: 'Группа' } }))
    await pass(3)
    expect(['now-title', 'now-artist', 'now-time'].map((each) => stand.sees(each))).toEqual([
      'a',
      'Группа',
      '1:01',
    ])
    expect(next()).toEqual(['b', 'c', 'd'])
    const html = page.html()
    expect(html.indexOf('data-test="remote"')).toBeLessThan(html.indexOf('<form'))
  })

  it('is text of other people, or has no name', async () => {
    const title = '<img src=x onerror=alert(1)>'
    await open({ playing: { ...sounding(), title }, next: [turn('b', { title: '' })] })
    expect(stand.sees('now-title')).toBe(title)
    expect(next()).toEqual(['untitled'])
    expect(stand.page?.find('img').exists()).toBe(false)
  })

  it('goes on by itself, and stands when the screen is silent', async () => {
    await open({ playing: sounding('a', 61, 2) })
    expect(stand.sees('now-time')).toBe('1:03')
    stand.answers[REMOTE] = noNetwork
    await pass(2)
    expect(stand.sees('now-time')).toBe('1:05')
    await pass(60)
    expect(stand.sees('now-time')).toBe('1:16')
    expect(stand.sees('remote-lost')).toBe(RU.remote_lost)
  })

  it('stands when it is not known when the screen has said it', async () => {
    await open({ playing: sounding('a', 61, null) })
    await pass(2)
    expect(stand.sees('now-time')).toBe('1:01')
    expect(secondOf(null, 5)).toBe(null)
  })

  it.each([
    ['none', 'remote_none'],
    ['open', 'remote_open'],
    ['on', 'remote_on'],
  ] as const)('on a screen that is: %s', async (screen, words) => {
    await open({ screen })
    expect(stand.sees('remote-screen')).toBe(words)
  })

  it('is asked for every three seconds while somebody looks', async () => {
    await open()
    await pass(2.9)
    expect(stand.calls(REMOTE)).toBe(1)
    await pass(0.1)
    expect(stand.calls(REMOTE)).toBe(2)
    visible.mockReturnValue('hidden')
    await comesBack()
    await pass(3600)
    expect(stand.calls(REMOTE)).toBe(2)
    visible.mockReturnValue('visible')
    await comesBack() // at once
    expect(stand.calls(REMOTE)).toBe(3)
    await stand.router?.push('/')
    await pass(60)
    expect(stand.calls(REMOTE)).toBe(3)
  })

  it('answered after the tab was hidden asks no more', async () => {
    let answer: (response: Response) => void = () => {}
    await open()
    stand.answers[REMOTE] = () => new Promise((resolve) => (answer = resolve))
    await pass(3)
    visible.mockReturnValue('hidden')
    await comesBack()
    answer(says(remote())() as Response)
    await settled()
    await pass(3600)
    expect(stand.calls(REMOTE)).toBe(2)
  })

  it.each<[string, Answer]>([
    ['no network', noNetwork],
    ['a failure', says({}, 500)],
    ['no remote', says({ ...remote(), screen: 'odd' })],
    ['a turn of no form', says({ ...remote(), next: [{ play: 1 }] })],
    ['null', says(null)],
  ])('may be asked for again: %s', async (_name, answer) => {
    stand.answers[REMOTE] = answer
    await stand.open(AT)
    expect(stand.sees('remote-failed')).toContain(RU.remote_failed)
    stand.answers[REMOTE] = says(remote())
    await stand.press('retry-remote')
    expect(stand.has('skip')).toBe(true)
  })

  it.each(['ended', 'closed'] as const)('of a party that is %s has no remote', async (state) => {
    stand.answers[READ] = says({ ...PARTY, state })
    await stand.open(AT)
    expect([stand.has('remote'), stand.calls(REMOTE)]).toEqual([false, 0])
  })
})

describe('a skip', () => {
  it('names the playing, and the button is silent till the screen has gone on', async () => {
    await open(PLAYS)
    stand.answers[SKIP] = told('done', { ...PLAYS, skipping: true })
    await stand.press('skip')
    expect(stand.sent(SKIP)).toEqual([{ play: 'play-a' }])
    expect([stand.sees('skip'), off('skip')]).toEqual(['remote_skipping', true])
    stand.answers[REMOTE] = says(remote({ ...PLAYS, skipping: true, scene: true }))
    await pass(3) // midnight is on the screen: it goes on after
    expect([stand.sees('skip'), off('skip')]).toEqual(['remote_after_scene', true])
    await stand.press('skip')
    expect(stand.calls(SKIP)).toBe(1)
    stand.answers[REMOTE] = says(remote({ playing: sounding('b', 0), next: [turn('c')] }))
    await pass(3)
    expect([stand.sees('skip'), off('skip'), stand.sees('now-title')]).toEqual([
      'remote_skip',
      false,
      'b',
    ])
  })

  it('of the last there is, and of one alone, is told in words', async () => {
    await open({ playing: sounding('a'), next: [turn('a', { play: 'again' })] })
    expect(stand.sees('alone')).toBe('remote_alone')
    stand.answers[SKIP] = told('nothing_next', { playing: sounding('a') })
    await stand.press('skip')
    expect(stand.sees('word')).toBe('remote_nothing_next')
    expect(stand.has('alone')).toBe(false)
  })

  it('has nothing to skip', async () => {
    await open()
    expect([off('skip'), off('shuffle')]).toEqual([true, true])
  })

  it('whose answer was lost asks what there is', async () => {
    await open(PLAYS)
    stand.answers[SKIP] = noNetwork
    stand.answers[REMOTE] = says(remote({ ...PLAYS, skipping: true }))
    await stand.press('skip')
    expect(stand.sees('command-wrong')).toBe(RU.remote_wrong)
    expect([stand.calls(REMOTE), off('skip')]).toEqual([2, true])
  })
})

describe('a shuffle', () => {
  it('names the shuffles there were', async () => {
    await open({ ...PLAYS, mix: 4 })
    stand.answers[SHUFFLE] = told('done', { ...PLAYS, mix: 5 })
    await stand.press('shuffle')
    expect(stand.sees('word')).toBe('remote_shuffled')
    stand.answers[SHUFFLE] = told('nothing_to_mix', { ...PLAYS, mix: 5 })
    await stand.press('shuffle')
    expect(stand.sees('word')).toBe('remote_nothing_to_mix')
    expect(stand.sent(SHUFFLE)).toEqual([{ mix: 4 }, { mix: 5 }])
  })
})

describe('the look and the light', () => {
  it('are asked one by one', async () => {
    await open({ screen: 'none' })
    expect([pressed('looks'), pressed('lights')]).toEqual([['look_new_year'], ['light_show']])
    stand.answers[LOOK] = told('done', { look: 'golden' })
    await press('looks', 'look_golden')
    stand.answers[LOOK] = told('done', { look: 'golden', light: 'off' })
    await press('lights', 'light_off')
    expect(stand.sent(LOOK)).toEqual([{ look: 'golden' }, { light: 'off' }])
    expect([pressed('looks'), pressed('lights')]).toEqual([['look_golden'], ['light_off']])
    expect(stand.sees('lights')).toContain('remote_light_hint')
  })

  it('stay as they were when the command did not come', async () => {
    await open()
    stand.answers[LOOK] = noNetwork
    await press('looks', 'look_neon')
    expect([pressed('looks'), stand.has('command-wrong')]).toEqual([['look_new_year'], true])
  })

  it('an answer to a question before a command does not undo it', async () => {
    let answer: (response: Response) => void = () => {}
    await open()
    stand.answers[REMOTE] = () => new Promise((resolve) => (answer = resolve))
    await pass(3)
    stand.answers[LOOK] = told('done', { look: 'neon' })
    await press('looks', 'look_neon')
    answer(says(remote())() as Response)
    await settled()
    expect(pressed('looks')).toEqual(['look_neon'])
  })
})

describe('the rehearsal', () => {
  const NONE = 'rehearse_none'
  it.each<[string, Partial<Remote>, string]>([
    ['no screen', { screen: 'none' }, NONE],
    ['one not begun', { screen: 'open' }, 'rehearse_open'],
    ['one on its way', { rehearsal: 'waiting' }, 'rehearse_waiting'],
    ['one that is on', { rehearsal: 'on' }, 'rehearse_on'],
    ['the true one near', { midnight: true }, 'rehearse_midnight'],
  ])('is not begun, and it says why: %s', async (_name, given, words) => {
    await open(given)
    expect([off('rehearse'), stand.sees('rehearse-said')]).toEqual([true, words])
  })

  it('asks first, for it stops the music', async () => {
    await open(PLAYS)
    await stand.press('rehearse')
    expect(stand.sees('rehearse-asking')).toContain('rehearse_ask')
    await stand.press('rehearse-no')
    expect([stand.calls(REHEARSE), stand.has('rehearse')]).toEqual([0, true])
    vi.spyOn(crypto, 'randomUUID').mockReturnValue(PRESS)
    stand.answers[REHEARSE] = told('done', { ...PLAYS, rehearsal: 'waiting' })
    await stand.press('rehearse')
    await stand.press('rehearse-yes')
    expect(stand.sent(REHEARSE)).toEqual([{ id: PRESS }])
    expect([off('rehearse'), stand.sees('rehearse-said')]).toEqual([true, 'rehearse_waiting'])
    stand.answers[REMOTE] = says(remote({ ...PLAYS, rehearsal: 'lost' }))
    await pass(3)
    expect([off('rehearse'), stand.sees('rehearse-said')]).toEqual([false, RU.rehearse_lost])
  })

  it('sent again after a lost answer is the same press, and the next is another', async () => {
    await open()
    stand.answers[REHEARSE] = noNetwork
    for (const answer of [noNetwork, told('passed'), told('done')]) {
      stand.answers[REHEARSE] = answer
      await stand.press('rehearse')
      await stand.press('rehearse-yes')
    }
    const ids = stand.sent(REHEARSE).map(({ id }) => id)
    expect(ids[0]).toBe(ids[1])
    expect(ids[2]).not.toBe(ids[1])
  })
})

describe('an end while it is open', () => {
  it.each<[string, Answer, string]>([
    ['the party is over', error('conflict', 409), 'over'],
    ['the party is gone', error('not_found', 404), 'missing'],
    ['the session is out', nobody, 'door'],
  ])('%s', async (_name, answer, sees) => {
    await open(PLAYS)
    stand.answers[SKIP] = answer
    await stand.press('skip')
    expect([stand.has(sees), stand.has('remote')]).toEqual([true, false])
    const asked = stand.calls(REMOTE)
    await pass(30)
    expect(stand.calls(REMOTE)).toBe(asked)
  })
})

describe('how the fly speaks', () => {
  const FLY = `PUT ${TELL}/mc`
  const fly = (given: Partial<Remote['mc']> = {}): Partial<Remote> => ({
    mc: { edge: 'usual', pace: 'usual', model: true, shown: 7, most: 600, ...given },
  })

  it('is chosen by two presses, asked one by one, and what the model wrote is counted', async () => {
    await open(fly())
    expect([pressed('edges'), pressed('paces')]).toEqual([['mc_usual'], ['pace_usual']])
    expect(stand.sees('fly-count')).toBe('mc_count 7 600')
    expect(stand.sees('edge-hint')).toBe('mc_usual_hint')
    stand.answers[FLY] = told('done', fly({ edge: 'mild' }))
    await press('edges', 'mc_mild')
    stand.answers[FLY] = told('done', fly({ edge: 'mild', pace: 'often', shown: 600 }))
    await press('paces', 'pace_often')
    expect(stand.sent(FLY)).toEqual([{ edge: 'mild' }, { pace: 'often' }])
    expect([pressed('edges'), pressed('paces')]).toEqual([['mc_mild'], ['pace_often']])
    expect(stand.sees('edge-hint')).toBe('mc_mild_hint')
    expect(stand.sees('fly-count')).toBe('mc_full 600')
  })

  it('is chosen with no model too, and nothing is counted then', async () => {
    await open(fly({ model: false }))
    expect([stand.has('edges'), stand.has('paces'), stand.has('fly-count')]).toEqual([
      ...[true, true, false],
    ])
  })
})
