import { readFileSync } from 'node:fs'
import { expect, it } from 'vitest'
import { LATE_MS } from './screen/server'
import { END, LEAD } from './screen/show/midnight/clock.js'

// The remote says that the scene is on for as long as the server counts, and the screen plays
// it by numbers of its own.
const server = readFileSync('../backend/app/remote/rehearsal.py', 'utf-8')
const seconds = (name: string): number =>
  Number(new RegExp(`^${name} = ([0-9.]+)$`, 'm').exec(server)?.[1])

it('test_probe_MX_12 the scene is as long for the server as it is on the screen', () => {
  expect([seconds('LEAD_S'), seconds('AFTER_S')]).toEqual([LEAD, END])
  expect(seconds('WAITS_S') * 1000).toBe(LATE_MS)
})
