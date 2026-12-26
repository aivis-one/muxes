// The phrases of the fly that leads the party, and which of them is next.
//
// They are in the brand (mc/<language>.txt there tells their form), and are read and checked
// by nginx/package.js: a bad line is passed by alone, and /phrases.json has the good ones.
// ./coming.ts brings them.

export type Section = 'track' | 'order' | 'between' | 'near' | 'after'

export interface Names {
  track: string // '' -- it may not be said: a word of the file stands for it
  guest: string | null // null -- nobody asked for the track
  next: string | null // null -- there is no next one, and nothing is said of it
}

export interface Phrase {
  section: Section
  line: string
  bold: boolean
  winter: boolean
  drink: boolean
  spare: boolean
}

export interface Phrases {
  all: Phrase[]
  untitled: string
}

export interface Chosen {
  line: string // as the file has it
  text: string
  names: { track: boolean; next: boolean } // of which tracks it speaks, by a name of any kind
}

const FIELD = /\{(\w*)\}/g

export interface Wish {
  section: Section
  bold: boolean
  mild: boolean // none that is bold, though there be no other
  sober: boolean // nor one about alcohol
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
  { section, bold, mild, sober, winter, half }: Wish,
  random: () => number,
): Chosen | null {
  const known: Names = { ...names, track: names.track || untitled }
  if (known.next === '') known.next = untitled
  const fill = ({ line }: Phrase): Chosen => {
    const said = { track: /\{(track|guest)\}/.test(line), next: line.includes('{next}') }
    const text = line.replace(FIELD, (_, name: keyof Names) => known[name] ?? '')
    return { line, text, names: said }
  }
  const fits = (phrase: Phrase): boolean =>
    (winter || !phrase.winter) &&
    !(mild && phrase.bold) &&
    !(sober && phrase.drink) &&
    (known.track !== '' || !phrase.line.includes('{track}')) &&
    (!!known.guest || !phrase.line.includes('{guest}')) &&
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
