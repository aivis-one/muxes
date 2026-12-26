import { describe, expect, it } from 'vitest'
import { readSnapshot } from './form'

const entry = {
  play: 'p1',
  track: 't1',
  title: '',
  artist: '',
  said: 'a name',
  guest: 'Анна',
  from: 0.5,
  to: 60,
  loudness: -11,
  link: 'https://files.example.com/music/a?sign',
  file: 'f1',
  grid: null,
}
const look = { flies: 'neon', scene: 'neon-club', light: 'off' }
const whole = {
  version: 3,
  state: 'live',
  look,
  playing: { ...entry, second: 12 },
  next: [entry],
  now: 1_798_000_000_000,
  midnight: { at: 1_798_750_800_000, year: 2027 },
  winter: true,
  invite: 'https://telegram.example.com/bot?start=AbCdEf123456',
  stage: 2,
}

describe('a snapshot', () => {
  it('is read as it is, and a field the form does not have is passed by', () => {
    const raw = { ...whole, wish: 1, next: [{ ...entry, bpm: 124 }] }
    expect(readSnapshot(raw)).toEqual({ snapshot: whole, broken: [] })
    const quiet = { ...whole, playing: null, next: [] }
    expect(readSnapshot(quiet)?.snapshot).toEqual(quiet)
  })

  it('of a server that knows no fly yet is read as well', () => {
    const old = {
      ...whole,
      playing: null,
      next: [{ ...entry, said: 5, guest: 5 }],
      winter: 1,
      stage: 'x',
      invite: 'http://x',
    }
    expect(readSnapshot(old)?.snapshot).toEqual({
      ...{ ...old, winter: false, stage: 0, invite: null },
      next: [{ ...entry, said: '', guest: null }],
    })
  })

  it.each([
    null,
    'text',
    {},
    { ...whole, version: '3' },
    { ...whole, version: 1.5 },
    { ...whole, state: 'paused' },
    { ...whole, next: null },
  ])('of another form is none: %j', (raw) => {
    expect(readSnapshot(raw)).toBeNull()
  })

  it.each([
    { to: 0.4 },
    { to: 1.4 },
    { to: NaN },
    { from: -1 },
    { from: null },
    { loudness: null },
    { link: undefined },
    { title: 5 },
    { track: null },
  ])('names the entry that cannot be played, and keeps the others: %j', (wrong) => {
    const bad = { ...entry, play: 'p2', ...wrong }
    const read = readSnapshot({ ...whole, playing: bad, next: [bad, entry, null, entry] })
    expect(read?.broken).toEqual(['p2', 'p2'])
    expect(read?.snapshot.playing).toBeNull()
    expect(read?.snapshot.next).toEqual([entry]) // three are looked at, and no more
  })

  const piece = {
    ...{ firstBeat: 0.5, beatInterval: 0.5, downbeat: 1, barInterval: 2 },
    ...{ phraseAnchor: 1, phraseInterval: 16, inBorders: [1, 17], outBorders: [65, 81] },
  }
  const gridOf = (grid: unknown) =>
    readSnapshot({ ...whole, next: [{ ...entry, grid }] })?.snapshot.next[0]?.grid

  it('has the grid of a file, whole or of two stretches', () => {
    expect(gridOf({ ...piece, bpm: 120, confidence: 0.9 })).toEqual(piece)
    const uneven = { entry: { ...piece, from: 1, to: 60 }, exit: piece }
    expect(gridOf(uneven)).toEqual({ entry: piece, exit: piece })
    expect(gridOf({ ...uneven, exit: null })).toEqual({ entry: piece, exit: null })
    expect(gridOf({ ...piece, inBorders: [17, 'x', NaN, -3, 1], outBorders: 5 })).toEqual({
      ...{ ...piece, outBorders: [] },
    })
  })

  it.each([
    undefined,
    null,
    'grid',
    [],
    {},
    { ...piece, firstBeat: NaN },
    { ...piece, beatInterval: 0 },
    { ...piece, beatInterval: 0.001 },
    { ...piece, barInterval: -2 },
    { ...piece, phraseInterval: Infinity },
    { ...piece, downbeat: '1' },
    { entry: null, exit: {} },
  ])('plays a track whose grid is none: %j', (grid) => {
    expect(gridOf(grid)).toBeNull()
  })

  it('of a server that tells no file takes the track for it', () => {
    const old = { ...entry, file: undefined, grid: undefined }
    const read = readSnapshot({ ...whole, next: [old] })
    expect(read?.snapshot.next).toEqual([{ ...entry, file: 't1' }])
  })

  it.each([undefined, null, 5, {}, { at: 'x', year: 2027 }, { at: 1, year: 2027.5 }])(
    'has no midnight that is not one: %j',
    (midnight) => {
      expect(readSnapshot({ ...whole, midnight })?.snapshot.midnight).toBeNull()
    },
  )

  it('without a look has names nobody knows', () => {
    const read = readSnapshot({ ...whole, look: { flies: 7 } })
    expect(read?.snapshot.look).toEqual({ flies: '', scene: '', light: '' })
  })
})
