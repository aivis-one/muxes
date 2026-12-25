// The form of what the screen is told and of what it tells. The show knows nothing of where
// it comes from: that is a Source. The one of the server is ./server.ts, the probes have
// their own.

export type PartyState = 'upcoming' | 'live' | 'ended'

// The names of a look, as the show has them (show/skins); one it does not know changes nothing.
export interface Look {
  flies: string
  scene: string
  light: string
}

export interface Entry {
  play: string // one playing: the same track again in one evening is another `play`
  track: string
  title: string // text of other people, as the artist is; both may be empty
  artist: string
  from: number // where the sound of the file begins and ends, seconds
  to: number
  loudness: number // LUFS
  link: string // a secret: never on the console
}

export interface Snapshot {
  version: number // grows; one that is not above the last is dropped
  state: PartyState
  look: Look
  playing: (Entry & { second: number }) | null // what the server takes for sounding, and where it is
  next: Entry[] // three at the most, in order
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

export interface Source {
  // From now on snapshots and the command `skip` come to these two; the answer ends that.
  listen(to: { snapshot(raw: unknown): void; skip(play: string): void }): () => void
  // Events come in order. Bringing them over a lost connection is the source's work.
  send(event: ScreenEvent): void
  // «Начать шоу» is pressed: this screen plays now, and no other. Again it is nothing.
  begin(): void
  // A fresh snapshot, now.
  refresh(): void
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

function readEntry(raw: Fields): Entry | null {
  const { play, track, title, artist, from, to, loudness, link } = raw
  if (!isText(play) || !isText(track) || !isText(title) || !isText(artist) || !isText(link)) {
    return null
  }
  if (!isSecond(from) || !isSecond(to) || to - from < SHORTEST_S || !Number.isFinite(loudness)) {
    return null
  }
  return { play, track, title, artist, from, to, loudness: loudness as number, link }
}

// What came, or null when it is no snapshot. A field the form does not have is passed by; an
// entry that cannot be played does not take the others with it.
export function readSnapshot(raw: unknown): Read | null {
  if (!isFields(raw)) return null
  const { version, state, look, playing, next } = raw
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
    },
    broken,
  }
}
