import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { filled, lengthOf, sizeOf, Uploads } from './music'
import {
  API,
  AT,
  CHANGE,
  faulty,
  gone,
  ID,
  LOGOUT,
  MUSIC,
  music,
  noNetwork,
  nobody,
  PARTY,
  READ,
  REMOVE,
  RU,
  says,
  Sent,
  settled,
  Stand,
  TAKE,
  track,
  UPLOADS,
  type Answer,
} from './standin'

let stand: Stand
let places = 0
const placed: Answer = () =>
  new Response(JSON.stringify({ id: `place-${(places += 1)}` }), { status: 201 })
const missing = says({ error: { class: 'not_found', message: 'x' } }, 404)
const conflict = says({ error: { class: 'conflict', message: 'x' } }, 409)
const refusal = (word: unknown) => ({
  error: { class: 'invalid', message: 'x', fields: { file: word } },
})

beforeEach(() => {
  places = 0
  stand = new Stand()
  stand.answers[TAKE] = placed
  vi.stubGlobal(
    'confirm',
    vi.fn(() => false),
  )
})
afterEach(() => stand.close())

const file = (name: string, text = name) => new File([text], name, { type: 'text/html' })
const big = (name: string, size: number) =>
  Object.defineProperty(file(name), 'size', { value: size })

async function choose(...files: File[]): Promise<void> {
  const input = stand.page?.get('[data-test="files"]').element as HTMLInputElement
  Object.defineProperty(input, 'files', { value: files, configurable: true })
  input.dispatchEvent(new Event('change'))
  await rest()
}

async function drop(...files: File[]): Promise<Event> {
  const event = new Event('drop', { bubbles: true, cancelable: true })
  Object.defineProperty(event, 'dataTransfer', { value: { files } })
  stand.page?.get('[data-test="music"]').element.dispatchEvent(event)
  await rest()
  return event
}

// The fingerprint is counted off the page's own turn.
async function rest(): Promise<void> {
  for (let turn = 0; turn < 5; turn += 1) {
    await new Promise((resolve) => setTimeout(resolve, 0))
    await settled()
  }
}

const texts = (name: string) =>
  (stand.page?.findAll(`[data-test="${name}"]`) ?? []).map((each) => each.text())
const uploads = () =>
  (stand.page?.findAll('[data-test="upload"]') ?? []).map((each) => [
    each.get('bdi').text(),
    each.get('[data-test="said"]').text(),
  ])
const titles = () =>
  (stand.page?.findAll('[data-test="track"]') ?? []).map((each) => each.get('bdi').text())
const press = async (name: string, at = 0) => {
  await stand.page?.findAll(`[data-test="${name}"]`)[at]?.trigger('click')
  await rest()
}

describe('the files on their way', () => {
  it('goes from the page to the list', async () => {
    await stand.open(AT)
    expect(stand.sees('no-tracks')).toBe('no_tracks')
    await choose(file('a.mp3', 'abc'))
    expect(stand.sent(TAKE)).toEqual([
      {
        name: 'a.mp3',
        size: 3,
        sha256: 'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad',
      },
    ])
    const [sent] = Sent.all as [Sent]
    expect([sent.method, sent.address]).toEqual(['PUT', `${UPLOADS}/place-1`])
    expect(sent.withCredentials).toBe(true)
    expect(sent.headers).toEqual({ 'Content-Type': 'application/octet-stream' })
    expect((sent.body as File).name).toBe('a.mp3') // the file itself, no form
    expect(uploads()).toEqual([['a.mp3', 'file_sending']])
    await sent.gone(0.25)
    expect((stand.page?.get('progress').element as HTMLProgressElement).value).toBe(0.25)
    await sent.gone(1)
    expect(uploads()).toEqual([['a.mp3', 'file_saving']])
    await sent.back(200, track('1', { title: 'Песня', artist: 'Группа', seconds: 185.4 }))
    expect(uploads()).toEqual([])
    expect([titles(), stand.sees('artist'), stand.sees('length')]).toEqual([
      ['Песня'],
      'Группа',
      '3:05',
    ])
  })

  it('go two at once, and the third when one is done', async () => {
    await stand.open(AT)
    await choose(file('a'), file('b'), file('c'), file('d'))
    expect(uploads().map(([, said]) => said)).toEqual([
      'file_sending',
      'file_sending',
      'file_waiting',
      'file_waiting',
    ])
    expect([Sent.all.length, stand.calls(TAKE)]).toEqual([2, 2])
    await Sent.all[1]?.back(200, track('b'))
    await rest()
    expect(Sent.all.map((each) => (each.body as File).name)).toEqual(['a', 'b', 'c'])
    expect(uploads().map(([name]) => name)).toEqual(['a', 'c', 'd'])
  })

  it('are chosen by the button, and dropped on the music', async () => {
    await stand.open(AT)
    const input = stand.page?.get('[data-test="files"]').element as HTMLInputElement
    const opened = vi.spyOn(input, 'click').mockImplementation(() => {})
    await stand.press('add-music')
    expect(opened).toHaveBeenCalledOnce()
    expect(input.multiple).toBe(true)
    expect((await drop(file('a'))).defaultPrevented).toBe(true)
    expect(Sent.all.length).toBe(1)
    const cleared = vi.spyOn(input, 'value', 'set')
    await choose(file('b')) // the same may be chosen again
    expect(cleared).toHaveBeenCalledWith('')
  })
})

describe('a file refused', () => {
  it.each([
    ['empty', 'file_empty', false],
    ['too_big', 'file_too_big', false],
    ['not_music', 'file_not_music', false],
    ['alac', RU.file_alac, false],
    ['twice', 'file_twice', false],
    ['too_many', RU.file_too_many, false],
    ['no_room', RU.file_no_room, false],
    ['broken', 'file_broken', true],
    ['of_a_newer_api', 'file_wrong', false],
    ['constructor', 'file_wrong', false],
  ])('says why, and the others go on: %s', async (word, sentence, again) => {
    await stand.open(AT)
    stand.answers[TAKE] = says(refusal(word), 422)
    await choose(file('a'))
    expect(uploads()).toEqual([['a', sentence]]) // by the first request
    stand.answers[TAKE] = placed
    await choose(file('b'), file('c'))
    await Sent.all[0]?.back(422, refusal(word)) // by the second
    expect(uploads()).toEqual([
      ['a', sentence],
      ['b', sentence],
      ['c', 'file_sending'],
    ])
    expect(stand.page?.findAll('[data-test="again"]').length).toBe(again ? 2 : 0)
    await Sent.all[1]?.back(200, track('c'))
    expect(titles()).toEqual(['c'])
    await press('drop')
    expect(uploads()).toEqual([['b', sentence]])
  })

  it('is refused by the page where it can tell', async () => {
    stand.answers[MUSIC] = says(music([track('1'), track('2')], { most: 5 }))
    await stand.open(AT)
    await choose(
      file('empty', ''),
      big('big', 50 * 2 ** 20 + 1),
      ...['a', 'b', 'c', 'd'].map((each) => file(each)),
    )
    expect(uploads()).toEqual([
      ['empty', RU.file_empty],
      ['big', RU.file_too_big],
      ['a', 'file_sending'],
      ['b', 'file_sending'],
      ['c', 'file_waiting'],
      ['d', RU.file_too_many],
    ])
    await choose(file('e')) // those on their way have their places
    expect(uploads().at(-1)).toEqual(['e', RU.file_too_many])
    expect(stand.calls(TAKE)).toBe(2)
  })

  it('of just fifty megabytes goes', async () => {
    await stand.open(AT)
    await choose(big('a', 50 * 2 ** 20))
    expect(uploads()).toEqual([['a', 'file_sending']])
  })

  it.each<[string, (sent: Sent) => Promise<void>]>([
    ['no network', (sent) => sent.lost()],
    ['the nginx', (sent) => sent.back(502, '<html>')],
    ['no storage', (sent) => sent.back(503, { error: { class: 'unavailable' } })],
    ['no track', (sent) => sent.back(200, { id: 7 })],
    ['its place is gone', (sent) => sent.back(404, {})],
    ['no word', (sent) => sent.back(422, { error: {} })],
  ])('goes again: %s', async (_name, broken) => {
    await stand.open(AT)
    await choose(file('a'), file('b'))
    await broken(Sent.all[0] as Sent)
    expect(uploads()).toEqual([
      ['a', RU.file_failed],
      ['b', 'file_sending'],
    ])
    await press('again')
    expect([Sent.all.length, uploads()[0]]).toEqual([3, ['a', 'file_sending']])
    expect(Sent.all[2]?.address).toBe(`${UPLOADS}/place-3`) // a place of its own
    await Sent.all[2]?.back(200, track('a'))
    expect(titles()).toEqual(['a'])
  })

  // MX-26: a second press sent the file twice, and the track of the second was deleted.
  describe('goes again once for a refusal', () => {
    const taken = vi.fn()
    let uploads: Uploads
    const only = () => uploads.list[0] as Uploads['list'][number]
    beforeEach(async () => {
      taken.mockClear()
      uploads = new Uploads(API, ID, { stored: taken, over() {}, missing() {}, out() {} })
      uploads.add([file('a')], 5)
      await rest()
      await Sent.all[0]?.lost()
    })
    afterEach(() => uploads.stop())
    const deleted = () => stand.asked.filter(([call]) => call.startsWith('DELETE')).length

    it('pressed twice, it is sent once, and its track stays', async () => {
      expect([only().stage, only().again]).toEqual(['refused', true])
      const one = only()
      uploads.again(one)
      expect(one.again).toBe(false)
      uploads.again(one)
      await rest()
      uploads.again(one)
      await rest()
      expect(Sent.all.length).toBe(2)
      await Sent.all[1]?.back(200, track('a'))
      uploads.again(one)
      await rest()
      expect([taken.mock.calls.length, deleted(), Sent.all.length]).toEqual([1, 0, 2])
    })

    it('pressed while it is held, it goes on waiting', async () => {
      uploads.again(only())
      await rest()
      await Sent.all[1]?.back(422, refusal('at_once'))
      expect(only().stage).toBe('held')
      uploads.again(only())
      await rest()
      expect([only().stage, Sent.all.length]).toEqual(['held', 2])
    })

    it('cancelled at once, it is not sent', async () => {
      const one = only()
      uploads.again(one)
      uploads.drop(one)
      uploads.again(one)
      await rest()
      expect([uploads.list.length, Sent.all.length]).toEqual([0, 1])
    })

    it('refused again, it may go again', async () => {
      uploads.again(only())
      await rest()
      await Sent.all[1]?.lost()
      expect([only().stage, only().again]).toEqual(['refused', true])
      uploads.again(only())
      await rest()
      expect(Sent.all.length).toBe(3)
    })
  })

  it.each<[string, Answer]>([
    ['no network', noNetwork],
    ['a failure', says({}, 500)],
    ['no place', says({}, 201)],
  ])('goes again when it got no place: %s', async (_name, answer) => {
    stand.answers[TAKE] = answer
    await stand.open(AT)
    await choose(file('a'))
    expect([uploads(), Sent.all.length]).toEqual([[['a', RU.file_failed]], 0])
    stand.answers[TAKE] = placed
    await press('again')
    expect(uploads()).toEqual([['a', 'file_sending']])
  })

  it('chosen again takes the place of its refusal', async () => {
    stand.answers[TAKE] = noNetwork
    await stand.open(AT)
    await choose(file('a'), file('b'))
    stand.answers[TAKE] = placed
    await choose(file('a'))
    expect(uploads()).toEqual([
      ['b', RU.file_failed],
      ['a', 'file_sending'],
    ])
  })

  it('that cannot be read says so', async () => {
    await stand.open(AT)
    const lost = file('a')
    lost.arrayBuffer = () => Promise.reject(new DOMException('gone', 'NotFoundError'))
    await choose(lost, file('b'))
    expect(uploads()).toEqual([
      ['a', 'file_unread'],
      ['b', 'file_sending'],
    ])
  })
})

describe('a place that has served', () => {
  it('is asked anew, once', async () => {
    await stand.open(AT)
    await choose(file('a'))
    await Sent.all[0]?.back(409, { error: { class: 'conflict' } })
    await rest()
    expect(Sent.all.map((each) => each.address)).toEqual([
      `${UPLOADS}/place-1`,
      `${UPLOADS}/place-2`,
    ])
    await Sent.all[1]?.back(409, { error: { class: 'conflict' } })
    await rest()
    expect([Sent.all.length, uploads()]).toEqual([2, [['a', RU.file_failed]]])
  })
})

describe('cancelled', () => {
  const back = (place: string) => `DELETE ${API}/api/v1${AT}/tracks/${place}`

  it('a file on its way is cut off, its place given back, and the next goes', async () => {
    stand.answers[back('place-1')] = gone
    await stand.open(AT)
    await choose(file('a'), file('b'), file('c'))
    await press('drop')
    expect(Sent.all[0]?.aborted).toBe(true)
    expect(stand.calls(back('place-1'))).toBe(1)
    expect(uploads()).toEqual([
      ['b', 'file_sending'],
      ['c', 'file_sending'],
    ])
  })

  it('a file that waits asks for nothing', async () => {
    await stand.open(AT)
    await choose(file('a'), file('b'), file('c'))
    await press('drop', 2)
    await Sent.all[0]?.back(200, track('a'))
    await rest()
    expect([Sent.all.length, stand.calls(TAKE)]).toEqual([2, 2])
  })

  it('a file while it asks for a place gives it back', async () => {
    stand.answers[back('place-1')] = gone
    let answer: (response: Response) => void = () => {}
    stand.answers[TAKE] = () => new Promise((resolve) => (answer = resolve))
    await stand.open(AT)
    await choose(file('a'))
    expect(uploads()).toEqual([['a', 'file_reading']])
    await press('drop')
    answer(await placed())
    await rest()
    expect([Sent.all.length, stand.calls(back('place-1'))]).toEqual([0, 1])
  })
})

describe('what ends meanwhile', () => {
  it('a party that is over takes no more; what has a place comes, what is there stays', async () => {
    stand.answers[MUSIC] = says(music([track('1')]))
    await stand.open(AT)
    await choose(file('a'))
    stand.answers[TAKE] = conflict
    await choose(file('b'), file('c'))
    const over = 'file_over'
    expect(uploads()).toEqual([
      ['a', 'file_sending'],
      ['b', over],
      ['c', over],
    ])
    expect([stand.sees('state'), stand.has('over')]).toEqual(['ended', true])
    expect(stand.has('add-music')).toBe(false)
    expect([titles(), stand.has('track-remove')]).toEqual([['1'], true])
    await Sent.all[0]?.back(200, track('a'))
    expect([titles(), Sent.all.length]).toEqual([['1', 'a'], 1])
    await drop(file('d'))
    expect([uploads().length, stand.calls(TAKE)]).toEqual([2, 2])
  })

  it('a file whose place was asked for then is told so too, whatever came back', async () => {
    let answer: (response: Response) => void = () => {}
    const answers: Answer[] = [
      conflict,
      () => new Promise((_resolve, reject) => (answer = () => reject(new TypeError('lost')))),
    ]
    stand.answers[TAKE] = () => (answers.shift() as Answer)()
    await stand.open(AT)
    await choose(file('a'), file('b'))
    answer(new Response())
    await rest()
    expect(uploads().map(([, said]) => said)).toEqual([RU.file_over, RU.file_over])
  })

  it('a party that is gone is no party', async () => {
    stand.answers[TAKE] = missing
    await stand.open(AT)
    await choose(file('a'), file('b'))
    expect(stand.has('missing')).toBe(true)
  })

  it.each(['a place', 'the file'])('a session: the door, at the same address: %s', async (at) => {
    await stand.open(AT)
    if (at === 'a place') {
      stand.answers[TAKE] = nobody
    }
    await choose(file('a'), file('b'), file('c'))
    await Sent.all[0]?.back(401, {})
    await rest()
    expect([stand.has('door'), window.location.pathname]).toEqual([true, AT])
    expect(stand.calls(TAKE)).toBeLessThan(3) // the third file asks for nothing
    expect(Sent.all.length).toBe(at === 'a place' ? 0 : 2)
    expect(Sent.all.slice(1).every((each) => each.aborted)).toBe(true)
  })
})

describe('leaving', () => {
  const closing = () => {
    const event = new Event('beforeunload', { cancelable: true })
    window.dispatchEvent(event)
    return event.defaultPrevented
  }

  it('is asked about while a file is on its way, and then alone', async () => {
    const left = vi.spyOn(window, 'removeEventListener')
    await stand.open(AT)
    expect(closing()).toBe(false)
    await choose(file('a'))
    expect(closing()).toBe(true)
    await stand.router?.push('/')
    expect(window.confirm).toHaveBeenCalledWith(RU.file_leave)
    expect([window.location.pathname, Sent.all[0]?.aborted]).toEqual([AT, false])
    vi.mocked(window.confirm).mockReturnValue(true)
    await stand.router?.push('/')
    await rest()
    expect([window.location.pathname, Sent.all[0]?.aborted]).toEqual(['/', true])
    expect(closing()).toBe(false)
    expect(left).toHaveBeenCalledWith('beforeunload', expect.any(Function))
  })

  it('with a refusal to be read, or none, is not', async () => {
    await stand.open(AT)
    await choose(file('a', ''))
    expect([uploads().length, closing()]).toEqual([1, false])
    await stand.router?.push('/')
    expect(window.confirm).not.toHaveBeenCalled()
    expect(window.location.pathname).toBe('/')
  })

  it.each([
    ['the party deleted', REMOVE, ['remove', 'remove-yes']],
    ['a sign-out', LOGOUT, ['sign-out']],
  ])('is not asked about after %s', async (_name, call, presses) => {
    stand.answers[call] = gone
    await stand.open(AT)
    await choose(file('a'))
    for (const each of presses) {
      await press(each)
    }
    expect(window.confirm).not.toHaveBeenCalled()
    expect([window.location.pathname, Sent.all[0]?.aborted]).toEqual(['/', true])
  })
})

describe('the music that is there', () => {
  const TAG = '<img src=x onerror=alert(1)>'

  it('is shown as text, with what is known of it', async () => {
    stand.answers[MUSIC] = says(
      music([track('1', { title: TAG, artist: TAG, seconds: 3725 }), track('2', { title: '' })], {
        used: 340 * 2 ** 20,
      }),
    )
    const page = await stand.open(AT)
    expect(titles()).toEqual([TAG, 'untitled'])
    expect([texts('artist'), texts('length')]).toEqual([[TAG], ['1:02:05']])
    const count = stand.sees('music-count').replace(/\s/g, ' ')
    expect(count).toContain('music_count 2 200')
    expect(count).toContain('music_room 340 МБ 10 ГБ')
    await choose(file(TAG))
    expect(uploads()[0]?.[0]).toBe(TAG)
    expect(page.find('img').exists()).toBe(false)
  })

  it('counts what has come', async () => {
    await stand.open(AT)
    const three = big('a', 3 * 2 ** 20)
    await choose(three)
    await Sent.all[0]?.back(200, track('a'))
    expect(stand.sees('music-count').replace(/\s/g, ' ')).toContain('music_room 3 МБ')
    expect(stand.sees('music-count')).toContain('music_count 1 200')
  })

  it('goes one by one, and the room is asked anew', async () => {
    const out = `DELETE ${API}/api/v1/parties/${ID}/tracks/1`
    stand.answers[MUSIC] = says(music([track('1'), track('2')], { used: 9 * 2 ** 20 }))
    stand.answers[out] = noNetwork
    await stand.open(AT)
    expect(stand.page?.get('[data-test="track-remove"]').attributes('aria-label')).toBe(
      'track_remove: 1',
    )
    await press('track-remove')
    expect(stand.sees('track-wrong')).toBe(RU.track_remove_failed)
    expect(titles()).toEqual(['1', '2'])
    stand.answers[out] = missing // removed elsewhere: what was wanted
    stand.answers[MUSIC] = noNetwork
    await press('track-remove')
    expect([titles(), stand.has('track-wrong')]).toEqual([['2'], false])
    const last = `DELETE ${API}/api/v1/parties/${ID}/tracks/2`
    stand.answers[last] = gone
    stand.answers[MUSIC] = says(music([track('3')], { used: 5 * 2 ** 20 }))
    await press('track-remove')
    expect(stand.sees('music-count').replace(/\s/g, ' ')).toContain('music_room 5 МБ')
    stand.answers[last.replace(/2$/, '3')] = nobody
    await press('track-remove')
    expect(stand.has('door')).toBe(true)
  })

  it.each<[string, Answer]>([
    ['no network', noNetwork],
    ['a failure', says({}, 500)],
    ['no music', says({ tracks: [{ id: 1 }], most: 1, used: 1, room: 1 })],
    ['no numbers', says({ ...music(), used: '1' })],
    ['null', says(null)],
  ])('can be asked for again: %s', async (_name, answer) => {
    stand.answers[MUSIC] = answer
    await stand.open(AT)
    expect(stand.sees('music-failed')).toContain(RU.music_failed)
    expect(stand.has('submit')).toBe(true) // the party is there all the same
    stand.answers[MUSIC] = says(music([track('1')]))
    await stand.press('retry-music')
    expect(titles()).toEqual(['1'])
  })

  it('of a party that comes again takes files again', async () => {
    stand.answers[READ] = says({ ...PARTY, state: 'ended' })
    await stand.open(AT)
    expect(stand.has('add-music')).toBe(false)
    stand.answers[CHANGE] = says(PARTY)
    await stand.submit()
    expect(stand.has('add-music')).toBe(true)
    stand.answers[CHANGE] = faulty({ name: 'empty' })
    await choose(file('a'))
    await stand.submit() // a form refused does not touch the files
    expect(uploads()).toEqual([['a', 'file_sending']])
  })
})

describe('the measure of a track', () => {
  const waiting = (id = '1') => track(id, { verdict: null, seconds: 200 })
  const visible = vi.fn<() => DocumentVisibilityState>()

  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    visible.mockReturnValue('visible')
    vi.spyOn(document, 'visibilityState', 'get').mockImplementation(visible)
  })
  afterEach(() => vi.useRealTimers())

  const pass = async (seconds: number) => {
    await vi.advanceTimersByTimeAsync(seconds * 1000)
    await settled()
  }

  it('is waited for, asked for every three seconds, and shown', async () => {
    stand.answers[MUSIC] = says(music([waiting('1'), waiting('2')]))
    await stand.open(AT)
    expect([texts('waits'), texts('length')]).toEqual([['track_waiting', 'track_waiting'], []])
    await pass(2.9)
    expect(stand.calls(MUSIC)).toBe(1)
    stand.answers[MUSIC] = says(music([track('1', { seconds: 185 }), waiting('2')]))
    await pass(0.1)
    expect([texts('waits'), texts('length')]).toEqual([['track_waiting'], ['3:05']])
    stand.answers[MUSIC] = says(music([track('1'), track('2')]))
    await pass(3)
    expect([texts('waits'), stand.calls(MUSIC)]).toEqual([[], 3])
    await pass(60)
    expect(stand.calls(MUSIC)).toBe(3) // nothing waits: nothing is asked
  })

  it.each([
    ['unplayable', 'track_unplayable'],
    ['silent', 'track_silent'],
    ['short', 'track_short'],
    ['lost', 'track_lost'],
    ['a word of tomorrow', 'track_unplayable'],
  ])('that is no good is named at its track: %s', async (verdict, words) => {
    stand.answers[MUSIC] = says(music([track('1', { verdict, seconds: 200 }), track('2')]))
    await stand.open(AT)
    const rows = stand.page?.findAll('[data-test="track"]') ?? []
    expect(rows[0]?.get('[data-test="flaw"]').text()).toBe(words)
    expect(rows[0]?.find('[data-test="length"]').exists()).toBe(false)
    expect(rows[0]?.find('[data-test="track-remove"]').exists()).toBe(true)
    expect(rows[1]?.find('[data-test="flaw"]').exists()).toBe(false)
    expect(stand.sees('music-count')).toContain('music_count 2 200') // it takes its place
  })

  it('is asked for while somebody looks', async () => {
    stand.answers[MUSIC] = says(music([waiting()]))
    await stand.open(AT)
    await pass(2)
    visible.mockReturnValue('hidden')
    document.dispatchEvent(new Event('visibilitychange'))
    await pass(60)
    expect(stand.calls(MUSIC)).toBe(1)
    visible.mockReturnValue('visible')
    document.dispatchEvent(new Event('visibilitychange'))
    await pass(3)
    expect(stand.calls(MUSIC)).toBe(2)
    await stand.router?.push('/')
    await pass(60)
    expect(stand.calls(MUSIC)).toBe(2)
  })

  it('is asked for through a network that blinked, the list in its place', async () => {
    stand.answers[MUSIC] = says(music([waiting()]))
    await stand.open(AT)
    stand.answers[MUSIC] = noNetwork
    await pass(3)
    expect([texts('waits').length, stand.has('music-failed')]).toEqual([1, false])
    stand.answers[MUSIC] = says(music([track('1', { seconds: 60 })]))
    await pass(3)
    expect(texts('length')).toEqual(['1:00'])
  })

  it('asked for before a track came or went does not undo that', async () => {
    let answer: (response: Response) => void = () => {}
    const slow: Answer = () => new Promise((resolve) => (answer = resolve))
    const old = music([waiting('1'), waiting('2')])
    stand.answers[MUSIC] = says(old)
    await stand.open(AT)
    vi.useRealTimers()
    await choose(file('a'))
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    document.dispatchEvent(new Event('visibilitychange'))
    stand.answers[MUSIC] = slow
    await pass(3)
    await Sent.all[0]?.back(200, waiting('a'))
    answer(new Response(JSON.stringify(old)))
    await settled()
    expect(titles()).toEqual(['1', '2', 'a'])
    // and the list is asked for again, though no answer was taken
    await pass(3)
    const late = answer
    stand.answers[`DELETE ${API}/api/v1/parties/${ID}/tracks/1`] = gone
    stand.answers[MUSIC] = noNetwork
    await stand.press('track-remove')
    late(new Response(JSON.stringify(music([...old.tracks, waiting('a')]))))
    await settled()
    expect(titles()).toEqual(['2', 'a'])
  })

  it('goes on after a track that has just come', async () => {
    await stand.open(AT)
    vi.useRealTimers()
    await choose(file('a'))
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    await Sent.all[0]?.back(200, waiting('a'))
    expect(texts('waits')).toEqual(['track_waiting'])
    stand.answers[MUSIC] = says(music([track('a')]))
    await pass(3)
    expect(texts('waits')).toEqual([])
  })

  it('has a term, and it is said', async () => {
    vi.setSystemTime(new Date('2027-01-02T00:00:00Z'))
    await stand.open(AT)
    expect(stand.sees('kept').replace(/\s/g, ' ')).toMatch(
      /^music_kept 31 января( 2027 г\.)?, 04:00$/,
    )
  })

  it('of no form is no music', async () => {
    stand.answers[MUSIC] = says(music([track('1', { verdict: undefined })]))
    await stand.open(AT)
    expect(stand.has('music-failed')).toBe(true)
  })
})

describe('in words', () => {
  it.each([
    [0.4, '0:00'],
    [59.6, '1:00'],
    [600, '10:00'],
    [3599.6, '1:00:00'],
    [86400, '24:00:00'],
  ])('%s seconds: %s', (seconds, words) => {
    expect(lengthOf(seconds)).toBe(words)
  })

  it.each([
    [0, '0 МБ'],
    [2 ** 20 * 1023, '1 023 МБ'],
    [2 ** 30 * 1.54, '1,5 ГБ'],
    [2 ** 30 * 10, '10 ГБ'],
  ])('%s bytes: %s', (bytes, words) => {
    expect(sizeOf(bytes).replace(/\s/g, ' ')).toBe(words)
  })

  it('a text is filled with what is given, and with nothing else', () => {
    expect(filled('{a} {b} {c}', { a: '{b}', b: '2' })).toBe('{b} 2 {c}')
  })
})
