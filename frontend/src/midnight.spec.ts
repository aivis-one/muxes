import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { API, AT, REMOTE, Stand, noNetwork, remote, says, type Answer } from './standin'

// The switch of midnight on the remote: what the owner presses, and what is said to them.

const SWITCH = `PUT ${API}/api/v1${AT}/midnight`

let stand: Stand
let on: boolean | null

beforeEach(() => {
  stand = new Stand()
  on = true
  stand.answers[REMOTE] = () => says(remote({ midnight_on: on }))()
  stand.answers[SWITCH] = () => {
    on = stand.sent(SWITCH).at(-1)?.on as boolean
    return says({ came: 'done', on })()
  }
})
afterEach(() => stand.close())

const pressed = () =>
  ['midnight-on', 'midnight-off'].map((name) =>
    stand.page?.get(`[data-test="${name}"]`).attributes('aria-pressed'),
  )

describe('the switch of midnight', () => {
  it('is on the remote of a party that has one, and there alone', async () => {
    await stand.open(AT)
    expect(stand.sees('midnight')).toContain('midnight_hint')
    expect(pressed()).toEqual(['true', 'false'])
    on = null
    await stand.open(AT)
    expect(stand.has('remote')).toBe(true)
    expect(stand.has('midnight')).toBe(false)
  })

  it('switches off and on, and has what the server says', async () => {
    await stand.open(AT)
    await stand.press('midnight-off')
    expect(stand.sent(SWITCH)).toEqual([{ on: false }])
    expect(pressed()).toEqual(['false', 'true'])
    expect(stand.has('midnight-word')).toBe(false)
    await stand.press('midnight-on')
    expect(stand.sent(SWITCH).at(-1)).toEqual({ on: true })
    expect(pressed()).toEqual(['true', 'false'])
  })

  it('says that the scene is on, and stays as it was', async () => {
    stand.answers[SWITCH] = says({ came: 'scene', on: true })
    await stand.open(AT)
    await stand.press('midnight-off')
    expect(stand.sees('midnight-word')).toBe('midnight_scene')
    expect(pressed()).toEqual(['true', 'false'])
  })

  it.each<[string, Answer]>([
    ['no network', noNetwork],
    ['a fault', says({}, 500)],
    ['another form', says({ came: 'later', on: false })],
  ])('says that it did not go: %s', async (_, answer) => {
    stand.answers[SWITCH] = answer
    await stand.open(AT)
    await stand.press('midnight-off')
    expect(stand.sees('midnight-word')).toBe('midnight_failed')
    expect(pressed()).toEqual(['true', 'false'])
  })

  it.each<[number, string]>([
    [401, 'door'],
    [404, 'missing'],
    [409, 'over'],
  ])('leaves with the party: %i', async (status, name) => {
    stand.answers[SWITCH] = says({}, status)
    await stand.open(AT)
    await stand.press('midnight-off')
    expect(stand.has(name)).toBe(true)
  })
})
