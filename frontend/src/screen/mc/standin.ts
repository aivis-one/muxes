// For the specs: phrases by the reader the server has. Those of the brand are not known here:
// PHRASES has as many of each kind as a brand may, with no joke in them.

import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import primer from '../../../nginx/package.js'
import type { Phrases } from './phrases'

export function read(text: string): { problems: string[]; phrases: Phrases } {
  const root = mkdtempSync(join(tmpdir(), 'phrases-'))
  try {
    mkdirSync(join(root, 'mc'))
    writeFileSync(join(root, 'primer-package.yaml'), 'schema: 1\ncontract: "2.0"\n')
    writeFileSync(join(root, 'mc', 'ru.txt'), text)
    const { problems, phrases } = primer.checkTexts(root, 'src/texts.json')
    return {
      problems: problems.filter((each) => each.startsWith('mc/ru.txt')),
      phrases: phrases.ru ?? { untitled: '', all: [] },
    }
  } finally {
    rmSync(root, { recursive: true })
  }
}

export const readPhrases = (text: string): Phrases => read(text).phrases

const KINDS: Record<string, number> = {
  'track spare': 1,
  track: 25,
  'track winter': 5,
  'track bold': 11,
  'track bold winter': 6,
  'order spare': 1,
  order: 28,
  'order bold': 11,
  'order winter': 2,
  'between spare': 1,
  between: 42,
  'between winter': 21,
  'between bold': 19,
  'between bold winter': 10,
  'near spare': 1,
  near: 27,
  'near bold': 13,
  'after spare': 1,
  after: 20,
  'after bold': 10,
}
export const PHRASES: Phrases = readPhrases(
  [
    '[untitled]\nсюрприз',
    ...Object.entries(KINDS).map(([kind, count]) => {
      const [section = ''] = kind.split(' ')
      const name = { track: '«{track}»! ', order: '{guest}, «{track}»! ' }[section] ?? ''
      const lines = Array.from({ length: count }, (_, i) => `${name}${kind}, number ${i + 1}.`)
      return `[${kind}]\n${lines.join('\n')}`
    }),
  ].join('\n'),
)
