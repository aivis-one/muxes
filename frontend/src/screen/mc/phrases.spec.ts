import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { PHRASES_PATH, isPhrases, loadPhrases } from './coming'
import { choose, type Wish } from './phrases'
import { PHRASES, read, readPhrases } from './standin'

const LONGEST = 120

const wish = (more: Partial<Wish> = {}): Wish => ({
  ...{ section: 'between', bold: false, mild: false, sober: false, winter: true, half: 0 },
  ...more,
})
const names = { track: 'Песня', guest: null, next: null }

// Changed by MX-20: the phrases came with the build, and the screen read them itself. They are
// of the brand, and nginx/package.js reads them.
describe('the phrases of a brand', () => {
  const good = ['Раз.', 'Это «{track}»!', 'Two, {track} — {next}.']

  it('test_probe_MX_20_a_bad_brand_is_refused: a bad phrase is named, and takes no other', () => {
    const bad: [string, string][] = [
      ['{guest} пляшет', '{guest} is nothing here'],
      ['Не закрыта {track', 'has a brace without its pair'],
      ['}{', 'has a brace without its pair'],
      ['{} пусто', '{} is nothing here'],
      ['а'.repeat(LONGEST + 1), 'longer than 120 characters'],
      [`${'а'.repeat(LONGEST - 49)}{track}`, 'longer than 120 characters'], // the name is long
      ['а'.repeat(500), 'longer than 120 characters'],
      ['знак\u0007', 'has a control character'],
      ['знак\u200b', 'has a control character'],
      ['<b>Раз</b>', 'has markup: texts are plain'],
      ['...', 'has no word'],
      ['Раз.', 'is there twice'],
    ]
    const lines = ['\uFEFF# note', 'nowhere', '[between]', ...good, ...bad.map(([line]) => line)]
    const { problems, phrases } = read([...lines, '', '[orders]', 'x'].join('\r\n'))
    expect(phrases.all.map(({ line }) => line)).toEqual(good)
    const numbered = problems.filter((each) => each.includes(': line '))
    expect(numbered).toEqual([
      'mc/ru.txt: line 2: is in no section',
      ...bad.map(([, why], i) => `mc/ru.txt: line ${i + 7}: ${why}`),
      'mc/ru.txt: line 20: [orders] is no section',
    ])
  })

  it('names the guest in every phrase of an order, and has room for both names', () => {
    const long = (count: number) => `${'а'.repeat(count)}{guest}{track}`
    const { problems, phrases } = read(
      ['[order]', 'Ура, {guest}!', 'Раз', long(50), long(51)].join('\n'),
    )
    expect(phrases.all.map(({ line }) => line)).toEqual(['Ура, {guest}!', long(50)])
    expect(problems.filter((each) => each.includes(': line '))).toEqual([
      'mc/ru.txt: line 3: has no {guest}',
      'mc/ru.txt: line 5: longer than 120 characters',
    ])
  })

  it('has {next} where a next one may be, and marks it knows', () => {
    const { all } = readPhrases('[track]\n{next} а\n[between loud]\nа\n[toString]\nб\n[between')
    expect(all).toEqual([])
  })

  it('must have a phrase and a spare one in every section', () => {
    expect(read('[near]\nа\n[near spare]\nб\n[after spare]\nв\n[untitled]\nг').problems).toEqual([
      'mc/ru.txt: [track] has no phrase',
      'mc/ru.txt: [track spare] has no phrase',
      'mc/ru.txt: [order] has no phrase',
      'mc/ru.txt: [order spare] has no phrase',
      'mc/ru.txt: [between] has no phrase',
      'mc/ru.txt: [between spare] has no phrase',
      'mc/ru.txt: [after] has no phrase',
    ])
  })

  it('gives up all that is of drink at one line', () => {
    const text = '[between]\nа\n[between bold drink]\nб\n[near drink]\nв'
    expect(readPhrases(text).all).toHaveLength(3)
    for (const each of [`[without drink]\n${text}`, `${text}\n[without drink]`]) {
      const { problems, phrases } = read(each)
      expect(phrases.all.map(({ line }) => line)).toEqual(['а'])
      expect(problems).toContain('mc/ru.txt: [near] has no phrase')
    }
  })

  it.each(['', '\n\n', '# all is notes', '<html>nothing</html>', '\u0000\u0001', '[between]'])(
    'may be no good at all, and then nothing is said: %j',
    (text) => {
      const phrases = readPhrases(text)
      expect(choose(phrases, names, [], wish(), Math.random)).toBeNull()
    },
  )

  it('have a spare line for where no other does', () => {
    const phrases = readPhrases('[between spare]\nЗапас.\n[between]\nСкоро {next}.')
    const say = (next: string | null) =>
      choose(phrases, { ...names, track: '', next }, [], wish(), Math.random)?.text
    expect(say(null)).toBe('Запас.')
    expect(say('Песня')).toBe('Скоро Песня.')
    expect(say('')).toBe('Запас.') // it may not be named, and there is no word for that
  })
})

describe('the choice', () => {
  const lines = Array.from({ length: 12 }, (_, i) => `Фраза ${String.fromCharCode(1072 + i)}`)
  const text = `[between]\n${lines.slice(0, 8).join('\n')}\n[between bold]\n${lines.slice(8).join('\n')}`
  const phrases = readPhrases(text)
  function evening(count: number, more: (i: number) => Partial<Wish> = () => ({})): string[] {
    const used: string[] = []
    for (let i = 0; i < count; i++) {
      const line = choose(phrases, names, used, wish(more(i)), Math.random)?.line as string
      const at = used.indexOf(line)
      if (at >= 0) used.splice(at, 1)
      used.push(line)
    }
    return used
  }

  it('repeats nothing while something is not said, and then takes the oldest', () => {
    const tone = (i: number) => ({ bold: i % 3 === 0 })
    const first = evening(12, tone)
    expect(new Set(first)).toEqual(new Set(lines))
    const again = choose(phrases, names, first, wish(), Math.random)?.line
    expect(again).toBe(first.find((line) => lines.indexOf(line) < 8))
  })

  it('begins with one half or with the other', () => {
    const [even, odd] = [0, 1].map((half) => new Set(evening(4, () => ({ half }))))
    expect([...(even as Set<string>)].filter((line) => odd?.has(line))).toEqual([])
  })

  it('keeps the New Year for its season', () => {
    const both = readPhrases('[between]\nПляшем.\n[between winter]\nЁлка.')
    const say = (winter: boolean, used: string[]) =>
      choose(both, names, used, wish({ winter }), Math.random)?.line
    expect(say(false, ['Пляшем.'])).toBe('Пляшем.')
    expect(say(true, ['Пляшем.'])).toBe('Ёлка.')
  })

  it('goes on after midnight with what is said at any hour', () => {
    const both = readPhrases('[between]\nПляшем.\n[after]\nУра!\n[after bold]\nУх!')
    const say = (used: string[]) =>
      choose(both, names, used, wish({ section: 'after' }), Math.random)?.line
    expect(say([])).toBe('Ура!')
    expect(say(['Ура!'])).toBe('Ух!')
    expect(say(['Ура!', 'Ух!'])).toBe('Пляшем.')
  })

  it('puts a name in as it is, whatever is in it', () => {
    const one = readPhrases('[track]\nЭто «{track}»!\n[untitled]\nсюрприз')
    const say = (track: string) =>
      choose(one, { ...names, track, next: 'Б' }, [], wish({ section: 'track' }), Math.random)?.text
    expect(say("{next} $& $' <b>")).toBe("Это «{next} $& $' <b>»!")
    expect(say('')).toBe('Это «сюрприз»!')
  })
})

describe('the way of the phrases to the screen', () => {
  let answers: (() => Response)[]
  beforeEach(() => {
    vi.useFakeTimers()
    vi.spyOn(Math, 'random').mockReturnValue(1)
    vi.spyOn(console, 'warn').mockImplementation(() => {})
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => {
        const answer = answers.shift()
        if (!answer) throw new TypeError('Failed to fetch')
        return answer()
      }),
    )
  })
  afterEach(() => {
    vi.useRealTimers()
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })

  it('is asked again until they are there', async () => {
    const says = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status })
    const spoilt = { untitled: '', all: [{ section: 'chat', line: 'а' }] }
    answers = [
      () => new Response('no', { status: 500 }),
      () => new Response('{'),
      () => says({ en: PHRASES }),
      () => says({ ru: spoilt }),
      () => says({ ru: PHRASES }),
    ]
    const came = vi.fn()
    void loadPhrases('ru').then(came)
    await vi.advanceTimersByTimeAsync(1_000 + 2_000 + 4_000 + 7_999)
    expect([came.mock.calls.length, vi.mocked(fetch).mock.calls.length]).toEqual([0, 4])
    await vi.advanceTimersByTimeAsync(1)
    expect(came).toHaveBeenCalledExactlyOnceWith(PHRASES)
    expect(vi.mocked(fetch).mock.calls[0]?.[0]).toBe(PHRASES_PATH)
    await vi.advanceTimersByTimeAsync(300_000)
    expect(fetch).toHaveBeenCalledTimes(5)
  })

  it('takes no answer of another form', () => {
    expect(isPhrases(PHRASES)).toBe(true)
    for (const bad of [null, [], {}, { untitled: '' }, { untitled: '', all: [null] }]) {
      expect(isPhrases(bad)).toBe(false)
    }
  })
})
