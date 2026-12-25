import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { EDGES, LIGHTS, LOOKS, PACES } from './remote'
// @ts-expect-error -- the donor's file, with no types
import { SKINS as wearing } from './screen/show/skins/index.js'
// @ts-expect-error -- as above
import { PROGRAMMES } from './screen/show/skins/lights.js'
import { KEYS } from './texts'

const SKINS = wearing as Record<string, { flies: string; scene: string }>

// Three places have the names of a look and of a light: the server, which keeps them; the
// remote, which shows them in words; and the screen, which puts them on and passes by what
// it does not know. They are one here, in order too: the first is what a party begins with.
const server = JSON.parse(readFileSync('../backend/app/parties/looks.json', 'utf-8')) as {
  looks: Record<string, unknown>
  lights: string[]
}

describe('test_probe_MX_12 the names of the looks and of the lights', () => {
  it('are the same on the server and on the screen', () => {
    const screen = Object.entries(SKINS).map(([name, { flies, scene }]) => [name, { flies, scene }])
    expect(screen.length).toBe(4)
    expect(Object.entries(server.looks)).toEqual(screen)
    expect(server.lights).toEqual(Object.keys(PROGRAMMES as object))
    expect(server.lights.length).toBe(3)
  })

  it('have a word each on the remote', () => {
    expect(LOOKS.map(([name]) => name)).toEqual(Object.keys(server.looks))
    expect(LIGHTS.map(([name]) => name)).toEqual(server.lights)
    const words = [...LOOKS, ...LIGHTS].map(([, key]) => key)
    expect(new Set(words).size).toBe(7)
    expect(KEYS).toEqual(expect.arrayContaining(words))
  })
})

describe('the edges and the paces of the fly', () => {
  it('are those of the server, with a word each on the remote', () => {
    const { edges, paces } = JSON.parse(
      readFileSync('../backend/app/mc/settings.json', 'utf-8'),
    ) as Record<'edges' | 'paces', Record<string, unknown>>
    expect(EDGES.map(([name]) => name)).toEqual(Object.keys(edges))
    expect(PACES.map(([name]) => name)).toEqual(Object.keys(paces))
    const words = [...EDGES.flatMap(([, ...keys]) => keys), ...PACES.map(([, key]) => key)]
    expect(new Set(words).size).toBe(9)
    expect(KEYS).toEqual(expect.arrayContaining(words))
  })
})
