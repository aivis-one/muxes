// What a language model has written for the fly, and how she speaks: the event `lines` of the
// stream (backend/app/mc/lines.py). It comes whole at every change.
//
// A line is the server's until the screen has said a word of it, `shown` or `unshown`, and
// one it has said a word of is not taken again, though it comes again: the word may still be
// on its way, or wait for the network.

import type { Section } from './phrases'

export interface Written {
  id: string
  play: string // the playing it is for: a line of `track` announces that very one
  section: Section
  edge: string
  bold: boolean
  text: string
}

export interface Manner {
  edge: string // how far her jokes go; its name is the server's
  bold: number // so many of `of` lines are bold
  of: number
  sober: boolean // nothing about alcohol
  gap: readonly [number, number] // seconds from one line to the next, the least and the most
}

export interface Lines extends Manner {
  lines: Written[]
}

// Until the server has said how.
export const USUAL: Manner = { edge: 'usual', bold: 1, of: 3, sober: false, gap: [35, 45] }

const SECTIONS: readonly unknown[] = ['track', 'between', 'near', 'after'] satisfies Section[]

type Fields = Record<string, unknown>
const isFields = (raw: unknown): raw is Fields => typeof raw === 'object' && raw !== null
const isText = (raw: unknown): raw is string => typeof raw === 'string' && raw !== ''
const isCount = (raw: unknown): raw is number => Number.isSafeInteger(raw) && (raw as number) >= 0

const isWritten = (raw: unknown): raw is Written =>
  isFields(raw) &&
  [raw.id, raw.play, raw.edge, raw.text].every(isText) &&
  SECTIONS.includes(raw.section) &&
  typeof raw.bold === 'boolean'

// null -- it is of no such form, and all stays as it was.
export function readLines(raw: unknown): Lines | null {
  if (!isFields(raw) || !Array.isArray(raw.gap) || !Array.isArray(raw.lines)) return null
  const { edge, bold, of, sober, gap, lines } = raw
  const [least, most] = gap as unknown[]
  if (!isText(edge) || !isCount(bold) || !isCount(of) || of === 0 || bold > of) return null
  if (!isCount(least) || !isCount(most) || most < least || typeof sober !== 'boolean') return null
  return { edge, bold, of, sober, gap: [least, most], lines: lines.filter(isWritten) }
}
