// The form of what the screen is told and of what it tells. The show knows nothing of where
// it comes from: that is a Source. The one of the server is ./server.ts, the probes have
// their own.

import { inviteOf } from './code'

export type PartyState = 'upcoming' | 'live' | 'ended'

// The names of a look, as the show has them (show/skins); one it does not know changes nothing.
export interface Look {
  flies: string
  scene: string
  light: string
}

// The measured beat of a track, or of a stretch of it: a line of beats, of bars of four and of
// phrases, seconds of the file, and the borders of the phrases where another track may go over
// into it, and it into another.
export interface Piece {
  firstBeat: number
  beatInterval: number
  downbeat: number
  barInterval: number
  phraseAnchor: number
  phraseInterval: number
  inBorders: number[]
  outBorders: number[]
}

// An uneven track has one where it is entered and one where it is left.
export type Grid = Piece | { entry: Piece | null; exit: Piece | null }

export interface Entry {
  play: string // one playing: the same track again in one evening is another `play`
  track: string
  title: string // text of other people, as the artist is; both may be empty
  artist: string
  said: string // the name as the fly may say it, or '' when it may not
  guest: string | null // who asked for it, '' when the name may not be shown; null -- nobody did
  from: number // where the sound of the file begins and ends, seconds
  to: number
  loudness: number // LUFS
  link: string // a secret: never on the console
  file: string // which file it is: the server may put a better one in its place, with a grid
  grid: Grid | null // of that very file; null -- there is none, or it is not sure
}

// The midnight of the New Year by the hours of the party's place, known from its beginning.
export interface Midnight {
  at: number // ms from 1970 UTC
  year: number // the one that comes
}

export interface Snapshot {
  version: number // grows; one that is not above the last is dropped
  state: PartyState
  look: Look
  playing: (Entry & { second: number }) | null // what the server takes for sounding, and where it is
  next: Entry[] // three at the most, in order
  now: number // the server's time as this was sent, ms from 1970 UTC; good of an old snapshot too
  midnight: Midnight | null // null: the hours of the party have none
  winter: boolean // the phrases of the New Year are in season
  invite: string | null // where the code leads a guest; null: there is none to show
  stage: number // which screen in turn has the party
}

export type Why =
  | 'file' // it does not play, or is not there: for good
  | 'link' // the link is out of time: a new one, of the same `play`, is awaited
  | 'network' // it was not brought; the screen goes on trying

export type ScreenEvent =
  | { type: 'started'; play: string } // it sounds: a transition to it has begun
  | { type: 'position'; play: string; second: number } // every few seconds
  | { type: 'finished'; play: string } // it is over, and silence follows
  | { type: 'failed'; play: string; why: Why }
  | { type: 'shown' | 'unshown'; line: string } // a line of the server's: it was said, or will not be

export interface Source {
  // From now on snapshots and the commands come here; the answer ends that.
  listen(to: Listener): () => void
  // Events come in order. Bringing them over a lost connection is the source's work.
  send(event: ScreenEvent): void
  // The button that begins the show is pressed: this screen plays now, and no other. Again it is nothing.
  begin(): void
  // A fresh snapshot, now, though nothing changed: for a new link, or for its `now`.
  refresh(): void
}

export interface Listener {
  snapshot(raw: unknown): void
  skip(play: string): void // leave this playing; of another one -- nothing
  rehearse(id: string): void // the scene of midnight, now; the same `id` again -- nothing
  lines(raw: unknown): void // what the server has for the fly to say (./mc/lines.ts)
}

export const AHEAD = 3
const SHORTEST_S = 1 // less than that is no sound to play

export interface Read {
  snapshot: Snapshot
  broken: string[] // the plays that came without what is needed to play them
}

type Fields = Record<string, unknown>
const isFields = (raw: unknown): raw is Fields => typeof raw === 'object' && raw !== null
const isText = (raw: unknown): raw is string => typeof raw === 'string'
const isSecond = (raw: unknown): raw is number => Number.isFinite(raw) && (raw as number) >= 0

const COUNTS = ['firstBeat', 'downbeat', 'phraseAnchor'] as const
const INTERVALS = ['beatInterval', 'barInterval', 'phraseInterval'] as const
const SHORTEST_BEAT_S = 0.1 // a shorter one is none, and a tiny one counts to infinity

function readPiece(raw: unknown): Piece | null {
  if (!isFields(raw)) return null
  if (!COUNTS.every((name) => Number.isFinite(raw[name]))) return null
  if (
    !INTERVALS.every((name) => Number.isFinite(raw[name]) && Number(raw[name]) >= SHORTEST_BEAT_S)
  )
    return null
  const numbers = raw as unknown as Piece
  const borders = (list: unknown): number[] =>
    Array.isArray(list) ? list.filter(isSecond).sort((a, b) => a - b) : []
  return {
    firstBeat: numbers.firstBeat,
    beatInterval: numbers.beatInterval,
    downbeat: numbers.downbeat,
    barInterval: numbers.barInterval,
    phraseAnchor: numbers.phraseAnchor,
    phraseInterval: numbers.phraseInterval,
    inBorders: borders(raw.inBorders),
    outBorders: borders(raw.outBorders),
  }
}

// A grid that is not one takes nothing from the track: it fades plainly.
function readGrid(raw: unknown): Grid | null {
  const whole = readPiece(raw)
  if (whole || !isFields(raw)) return whole
  const [entry, exit] = [readPiece(raw.entry), readPiece(raw.exit)]
  return entry || exit ? { entry, exit } : null
}

function readEntry(raw: Fields): Entry | null {
  const { play, track, title, artist, said, from, to, loudness, link } = raw
  if (!isText(play) || !isText(track) || !isText(title) || !isText(artist) || !isText(link)) {
    return null
  }
  if (!isSecond(from) || !isSecond(to) || to - from < SHORTEST_S || !Number.isFinite(loudness)) {
    return null
  }
  return {
    ...{ play, track, title, artist, from, to, link },
    said: isText(said) ? said : '',
    guest: isText(raw.guest) ? raw.guest : null,
    loudness: loudness as number,
    file: isText(raw.file) ? raw.file : track,
    grid: readGrid(raw.grid),
  }
}

function readMidnight(raw: unknown): Midnight | null {
  if (!isFields(raw)) return null
  const { at, year } = raw
  return Number.isFinite(at) && Number.isInteger(year)
    ? { at: at as number, year: year as number }
    : null
}

// What came, or null when it is no snapshot. A field the form does not have is passed by; an
// entry that cannot be played does not take the others with it.
export function readSnapshot(raw: unknown): Read | null {
  if (!isFields(raw)) return null
  const { version, state, look, playing, next, now, midnight } = raw
  if (!Number.isSafeInteger(version) || !Array.isArray(next)) return null
  if (state !== 'upcoming' && state !== 'live' && state !== 'ended') return null
  const broken: string[] = []
  const entryOf = (each: unknown): Entry | null => {
    const entry = isFields(each) ? readEntry(each) : null
    if (entry === null && isFields(each) && isText(each.play)) broken.push(each.play)
    return entry
  }
  const names = isFields(look) ? look : {}
  const name = (key: keyof Look): string => (isText(names[key]) ? names[key] : '')
  const sounding = playing === null || playing === undefined ? null : entryOf(playing)
  const second = isFields(playing) && isSecond(playing.second) ? playing.second : 0
  return {
    snapshot: {
      version: version as number,
      state,
      look: { flies: name('flies'), scene: name('scene'), light: name('light') },
      playing: sounding && { ...sounding, second },
      next: next
        .slice(0, AHEAD)
        .map(entryOf)
        .filter((entry) => entry !== null),
      now: Number.isFinite(now) ? (now as number) : NaN,
      midnight: readMidnight(midnight),
      winter: raw.winter === true,
      invite: inviteOf(raw.invite),
      stage: Number.isSafeInteger(raw.stage) ? (raw.stage as number) : 0,
    },
    broken,
  }
}
