import { readFileSync, readdirSync } from 'node:fs'
import { gzipSync } from 'node:zlib'
import { describe, expect, it } from 'vitest'

// The page of the cabinet, with all it loads at once, compressed: 49 kB when the screen came.
const CABINET_KB = 60

const file = (name: string): string => readFileSync(`dist/${name}`, 'utf-8')

// The scripts that come with the page: those of index.html and what they import, whatever
// the import is written like; one that waits for a call (`import(...)`) is not among them.
function withPage(html: string, read: (name: string) => string): string[] {
  const found = new Set(html.match(/assets\/[\w-]+\.js/g))
  for (const name of found) {
    const imports = read(name).matchAll(/(?:from|import)\s*["']\.\/([\w-]+\.js)["']/g)
    for (const [, each] of imports) found.add(`assets/${each}`)
  }
  return [...found]
}

describe('what the build has', () => {
  it('keeps the screen off the page of the cabinet', () => {
    const names = withPage(file('index.html'), file)
    expect(names.length).toBeGreaterThan(0)
    const code = names.map(file).join('')
    expect(code).not.toContain('WebGLRenderer')
    expect(gzipSync(code).length / 1000).toBeLessThan(CABINET_KB)
    const screen = readdirSync('dist/assets').filter((name) => name.startsWith('screen-'))
    expect(screen).toHaveLength(1)
    expect(file(`assets/${screen[0]}`)).toContain('WebGLRenderer')
  })

  it('finds a screen that came with the page', () => {
    const planted: Record<string, string> = {
      'assets/index-a.js': 'import{a as b}from"./shared-b.js";import("./late-d.js")',
      'assets/shared-b.js': 'import"./screen-c.js"',
      'assets/screen-c.js': '',
    }
    const names = withPage('<script src="/assets/index-a.js">', (name) => planted[name] as string)
    expect(names).toEqual(Object.keys(planted))
  })

  it('carries the licenses with the code', () => {
    const text = file('licenses.txt')
    for (const owner of [
      'Copyright (c) 2026 caffettino87',
      'Copyright (c) 2026 Ruben Gexhaw',
      'Copyright © 2010-2026 three.js authors',
      'Copyright (c) 2024-2026 Chrysovalantis Constantinou',
      'NeuroMechFly v2 assets vendored from flygym',
      'Apache License',
    ]) {
      expect(text).toContain(owner)
    }
  })
})
