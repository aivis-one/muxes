import { afterEach, describe, expect, it, vi } from 'vitest'
import { LONGEST, choose, readPhrases, type Section, type Wish } from './phrases'
import file from './phrases.txt?raw'

const warned = vi.spyOn(console, 'warn').mockImplementation(() => {})
afterEach(() => warned.mockClear())

const wish = (more: Partial<Wish> = {}): Wish => ({
  ...{ section: 'between', bold: false, winter: true, half: 0 },
  ...more,
})
const names = { track: 'Песня', next: null }

describe('the file that comes with the build', () => {
  const { all, untitled } = readPhrases(file)

  it('has no bad line, and a spare one in every section', () => {
    expect(warned).not.toHaveBeenCalled()
    expect(untitled).not.toBe('')
    expect(new Set(all.map(({ line }) => line)).size).toBe(all.length)
    for (const section of ['track', 'between', 'near', 'after']) {
      const own = all.filter((each) => each.section === section)
      expect(own.filter(({ spare }) => spare)).toHaveLength(1)
      expect(own.filter(({ spare, winter }) => !spare && !winter).length).toBeGreaterThan(25)
    }
  })

  it('gives up all that is of drink at one line', () => {
    const { all: sober } = readPhrases(`[without drink]\n${file}`)
    expect(all.length - sober.length).toBe(24)
    expect(sober.filter(({ line }) => /бокал|шампанск|похмель|рассол/i.test(line))).toEqual([])
    expect(readPhrases(`${file}\n[without drink]`).all).toEqual(sober)
  })
})

describe('any text of the form', () => {
  it('is read, and a bad line takes no other with it', () => {
    const good = ['Раз.', 'Это «{track}»!', 'Two, {track} — {next}.']
    const bad = [
      '{guest} пляшет', // a name nobody gives
      'Не закрыта {track',
      '}{',
      '{} пусто',
      'а'.repeat(LONGEST + 1),
      `${'а'.repeat(LONGEST - 49)}{track}`, // no room for a long name
      'знак\u0007',
      '...',
    ]
    const text = [
      '\uFEFF# note',
      'no section yet',
      '[between]',
      ...bad,
      ...good,
      '',
      '[order]',
      'x',
    ]
    const read = readPhrases(text.join('\r\n'))
    expect(read.all.map(({ line }) => line)).toEqual(good)
    expect(warned).toHaveBeenCalledTimes(bad.length + 3)
  })

  it('has {next} where a next one may be, and marks it knows', () => {
    const read = readPhrases('[track]\n{next}\n[between loud]\nа\n[toString]\nб\n[between')
    expect(read.all).toEqual([])
  })

  it.each(['', '\n\n', '# all is notes', '<html>nothing</html>', '\u0000\u0001', '[between]'])(
    'may be no good at all, and then nothing is said: %j',
    (text) => {
      const phrases = readPhrases(text)
      expect(choose(phrases, names, [], wish(), Math.random)).toBeNull()
    },
  )

  it('has its spare line where no other does', () => {
    const phrases = readPhrases('[between spare]\nЗапас.\n[between]\nСкоро {next}.')
    const say = (next: string | null) =>
      choose(phrases, { track: '', next }, [], wish(), Math.random)?.text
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
      choose(one, { track, next: 'Б' }, [], wish({ section: 'track' }), Math.random)?.text
    expect(say("{next} $& $' <b>")).toBe("Это «{next} $& $' <b>»!")
    expect(say('')).toBe('Это «сюрприз»!')
  })

  it('has room for the longest name in every phrase of the build', () => {
    const { all } = readPhrases(file)
    const long = 'Щ'.repeat(50)
    for (const each of all) {
      const one = { all: [{ ...each, spare: true }], untitled: '' }
      const section: Section = each.section
      const made = choose(one, { track: long, next: long }, [], wish({ section }), Math.random)
      expect(made?.text.length).toBeLessThanOrEqual(LONGEST)
    }
  })
})
