import { afterEach, describe, expect, it } from 'vitest'
import { Bench, texts } from './bench'
import { noise } from './tones'

let bench: Bench
afterEach(() => bench?.close())

const sound = (seconds: number, seed = 5): { body: Buffer } => ({
  body: noise({ seconds, db: -20, seed }),
})

describe('what the screen is told, and what it tells', () => {
  it('test_probe_MX_11_snapshots_out_of_order', async () => {
    bench = await Bench.open({ webgl: false })
    const names = ['a', 'b', 'c', 'd', 'e']
    const [a, b, c, d, e] = names.map((name) => bench.entry(name, sound(30), { to: 30 }))
    if (!a || !b || !c || !d || !e) throw new Error('five tracks')
    await bench.start()
    // a page loaded again: it goes on from the second the server names
    const first = await bench.tell([b, c, d], { version: 10, playing: { ...a, second: 9 } })
    await bench.until({ type: 'started', play: a.play })
    await bench.held(4)
    const position = async (): Promise<number> =>
      Number((await bench.text('clock'))?.split(' / ')[0]?.split(':')[1])
    expect(await position()).toBeGreaterThanOrEqual(9)

    // the same one again, and an old one after it: nothing
    await bench.tell([], { ...first, next: [e] })
    await bench.tell([e], { version: 9, state: 'ended' })
    expect(await bench.text('next')).toBe(`${texts.screen_next}: title of b`)
    // another order; what sounds is gone from it, and sounds on
    await bench.tell([c, b], { version: 11, playing: null })
    expect(await bench.text('next')).toBe(`${texts.screen_next}: title of c`)
    expect(await bench.text('current')).toBe('title of a')
    await bench.held(3)

    // skip: of another play, of a track that is not on -- nothing; of this one -- a fade
    await bench.skip(b.play)
    await bench.skip(crypto.randomUUID())
    expect(await bench.story()).toEqual([`started ${a.play}`])
    await bench.skip(a.play)
    await bench.until({ type: 'started', play: c.play }, 3)
    // in the fade: of the one that leaves -- nothing; of the one that comes, twice -- after it
    await bench.skip(a.play)
    await bench.tell([e, d, b], { version: 12 }) // the fade goes on
    await bench.skip(c.play)
    await bench.skip(c.play)
    await bench.until({ type: 'started', play: e.play }, 12)
    await bench.skip(c.play) // the one that leaves, with others to go to
    await bench.pause(9000)
    expect(await bench.text('current')).toBe('title of e')

    // the party is over: the track is played to its end, and no other comes
    await bench.tell([d, b], { version: 13, state: 'ended' })
    await bench.skip(e.play)
    await bench.until({ type: 'finished', play: e.play }, 25)
    expect(await bench.text('status')).toBe(texts.screen_ended)
    // and on again, with no press
    await bench.tell([d, b], { version: 14 })
    await bench.until({ type: 'started', play: d.play }, 5)
    // "skip" with nothing to go to is remembered
    await bench.tell([], { version: 15 })
    await bench.skip(d.play)
    await bench.pause(500)
    await bench.tell([b], { version: 16 })
    await bench.until({ type: 'started', play: b.play }, 3)
    expect(await bench.story()).toEqual([
      ...[a, c, e].map(({ play }) => `started ${play}`),
      `finished ${e.play}`,
      ...[d, b].map(({ play }) => `started ${play}`),
    ])
  })

  it('test_probe_MX_11_a_bad_track_is_told_once', async () => {
    bench = await Bench.open({ webgl: false })
    const good = sound(20)
    const expired = bench.entry('expired', { status: 403 })
    const missing = bench.entry('missing', { status: 404 })
    const noMusic = bench.entry('no-music', { body: Buffer.alloc(50_000, 'not music ') })
    await bench.start()
    await bench.tell([expired, missing, noMusic])
    await bench.until({ type: 'failed', play: noMusic.play, why: 'file' })
    const empty = bench.entry('empty', {})
    const fallen = bench.entry('fallen', { status: 502 })
    const plays = bench.entry('plays', good, { to: 20 })
    await bench.tell([empty, fallen, plays]) // the first that is there is taken
    await bench.until({ type: 'started', play: plays.play })
    const closed = bench.entry('closed', { ...good, closed: true })
    const cut = bench.entry('cut', { ...good, cut: true })
    const fresh = { ...expired, link: `${bench.storage}/fresh?signature=new` }
    bench.files.set('fresh', good)
    await bench.tell([closed, cut, fresh])
    await bench.held(2) // the one that sounds, and the one with a new link
    await bench.skip(plays.play)
    await bench.until({ type: 'started', play: fresh.play })
    // and it tries on, two seconds later at first
    const tries = () => bench.asked.filter((name) => name === 'cut').length
    await expect.poll(tries, { timeout: 10_000 }).toBeGreaterThan(1)
    await bench.pause(500)
    expect((await bench.story()).sort()).toEqual(
      [
        `failed ${expired.play} link`,
        `failed ${missing.play} file`,
        `failed ${noMusic.play} file`,
        `failed ${empty.play} file`,
        `failed ${fallen.play} network`,
        `failed ${closed.play} network`,
        `failed ${cut.play} network`,
        `started ${plays.play}`,
        `started ${fresh.play}`,
      ].sort(),
    )
    expect(bench.asked.filter((name) => name === 'expired')).toHaveLength(1)
    expect(bench.own()).not.toMatch(/title of|signature|127\.0\.0\.1|uncaught/)
  })

  it('test_probe_MX_11_a_title_is_text', async () => {
    bench = await Bench.open({ webgl: false })
    const title = '<img src=x onerror="document.title=1"><b>loud</b>'
    const track = randomTrack(title)
    const nameless = bench.entry('nameless', sound(12), { title: ' _ ' })
    expect(await bench.page.isVisible('.screen-no-picture')).toBe(true)
    await bench.tell([track, nameless])
    expect(await bench.text('next')).toBe(`${texts.screen_next}: <i>who</i> — ${title}`)
    await bench.start()
    await bench.until({ type: 'started', play: track.play })
    await bench.page.waitForFunction(() => window.locks > 0, null, { polling: 50 })
    expect(await bench.text('current')).toBe(`<i>who</i> — ${title}`)
    expect(await bench.text('next')).toBe(`${texts.screen_next}: ${texts.untitled}`)
    expect(await bench.page.locator('.screen :is(img, b, i)').count()).toBe(0)
    // the console has neither names nor links, whatever went wrong
    const broken = bench.entry('broken', { body: Buffer.alloc(9_000, 'x') }, { title: 'whisper' })
    const expired = bench.entry('expired', { status: 403 }, { title: 'whisper' })
    await bench.tell([broken, expired])
    await bench.until({ type: 'failed', play: expired.play, why: 'link' })
    await bench.skip(track.play)
    await bench.until({ type: 'failed', play: broken.play, why: 'file' })
    expect(bench.own()).toContain('no WebGL: the show has no picture')
    expect(bench.own()).not.toMatch(/whisper|loud|signature|127\.0\.0\.1|uncaught/)
    // and nothing is left of a screen that is taken down
    await bench.page.evaluate(() => window.bench.screen.unmount())
    await bench.held(0)
    expect(await bench.page.locator('.screen').count()).toBe(0)

    function randomTrack(text: string) {
      return bench.entry('markup', sound(20), { title: text, artist: '<i>who</i>', to: 20 })
    }
  })
})
