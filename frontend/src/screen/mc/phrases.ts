// The phrases of the fly that leads the party, and which of them is next.
//
// ./phrases.txt tells its own form. Any text of that form will do as well: nothing here knows
// what is in the one that came with the build. A bad line is passed by alone; a text with no
// good one leaves the fly silent, and the show goes on.

export type Section = 'track' | 'between' | 'near' | 'after'

export interface Names {
  track: string // '' -- it may not be said: a word of the file stands for it
  next: string | null // null -- there is no next one, and nothing is said of it
}

interface Phrase {
  section: Section
  line: string
  bold: boolean
  winter: boolean
  spare: boolean
  marks: string[]
}

export interface Phrases {
  all: Phrase[]
  untitled: string
}

export interface Chosen {
  line: string // as the file has it
  text: string
  names: { track: boolean; next: boolean } // of which tracks it speaks
}

export const LONGEST = 120
const NAME_LONGEST = 50
const FIELDS: Record<Section, string[]> = {
  track: ['track'],
  between: ['track', 'next'],
  near: ['track', 'next'],
  after: ['track', 'next'],
}
const FIELD = /\{(\w*)\}/g
const MARKS = ['bold', 'winter', 'drink', 'spare']

const lettersOf = (text: string): number => Array.from(text).length

function isGood(line: string, section: Section): boolean {
  const fields = Array.from(line.matchAll(FIELD), ([, name = '']) => name)
  const words = line.replace(FIELD, '')
  return (
    fields.every((name) => FIELDS[section].includes(name)) &&
    !/[{}\p{C}]/u.test(words) &&
    /\p{L}/u.test(words) &&
    lettersOf(words) + fields.length * NAME_LONGEST <= LONGEST
  )
}

export function readPhrases(text: string): Phrases {
  const all: Phrase[] = []
  const without = new Set<string>()
  let untitled = ''
  let head: string[] = []
  const bad = (line: string): void => console.warn(`a phrase is passed by: ${line.slice(0, 60)}`)
  for (const raw of text.split(/\r\n|\r|\n/)) {
    const line = raw.replace(/^\uFEFF/, '').trim()
    if (line === '' || line.startsWith('#')) continue
    if (line.startsWith('[')) {
      head = /^\[([\w\s]+)\]$/.exec(line)?.[1]?.trim().split(/\s+/) ?? []
      const [name = '', ...marks] = head
      if (name === 'without') marks.forEach((mark) => without.add(mark))
      const known = Object.hasOwn(FIELDS, name) || (name === 'untitled' && marks.length === 0)
      if (name !== 'without' && !(known && marks.every((mark) => MARKS.includes(mark)))) {
        bad(line)
        head = []
      }
      continue
    }
    const [name, ...marks] = head
    if (name === 'untitled' && lettersOf(line) <= NAME_LONGEST && !/[{}\p{C}]/u.test(line)) {
      untitled ||= line
    } else if (name && Object.hasOwn(FIELDS, name) && isGood(line, name as Section)) {
      const has = (mark: string): boolean => marks.includes(mark)
      const [bold, winter, spare] = [has('bold'), has('winter'), has('spare')]
      all.push({ section: name as Section, line, bold, winter, spare, marks })
    } else bad(line)
  }
  return { all: all.filter(({ marks }) => !marks.some((mark) => without.has(mark))), untitled }
}

export interface Wish {
  section: Section
  bold: boolean
  winter: boolean
  // Two laptops of one party know nothing of each other: each begins with its own half.
  half: number
}

// A phrase nobody has heard, and when all are heard, the one that was heard longest ago.
// `used`: the lines that were said, the last one at the end.
export function choose(
  { all, untitled }: Phrases,
  names: Names,
  used: string[],
  { section, bold, winter, half }: Wish,
  random: () => number,
): Chosen | null {
  const known: Names = { track: names.track || untitled, next: names.next }
  if (known.next === '') known.next = untitled
  const fill = ({ line }: Phrase): Chosen => {
    const said = { track: line.includes('{track}'), next: line.includes('{next}') }
    const text = line.replace(FIELD, (_, name: keyof Names) => known[name] ?? '')
    return { line, text, names: said }
  }
  const fits = (phrase: Phrase): boolean =>
    (winter || !phrase.winter) &&
    (known.track !== '' || !phrase.line.includes('{track}')) &&
    (!!known.next || !phrase.line.includes('{next}'))
  const of = (name: Section): Phrase[] => all.filter((each) => each.section === name && fits(each))

  // what is said after midnight goes on with what is said at any hour
  const sections = section === 'after' ? [section, 'between' as const] : [section]
  const pools = sections.map((name) => of(name).filter(({ spare }) => !spare))
  const heard = new Map(used.map((line, i) => [line, i]))
  for (const pool of pools) {
    const fresh = pool.filter(({ line }) => !heard.has(line))
    const mine = fresh.filter(
      ({ line }) => all.findIndex((each) => each.line === line) % 2 === half,
    )
    for (const some of [
      mine.filter((each) => each.bold === bold),
      fresh.filter((each) => each.bold === bold),
      fresh,
    ]) {
      const one = some[Math.floor(random() * some.length)]
      if (one) return fill(one)
    }
  }
  const pool = pools.flat()
  const toned = pool.filter((each) => each.bold === bold)
  const [oldest] = (toned.length ? toned : pool).sort(
    (a, b) => (heard.get(a.line) ?? 0) - (heard.get(b.line) ?? 0),
  )
  const last = oldest ?? of(section).find(({ spare }) => spare)
  return last ? fill(last) : null
}
