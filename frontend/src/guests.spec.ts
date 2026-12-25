import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { API, AT, gone, noNetwork, PARTY, READ, RU, says, Stand } from './standin'

const CODE = `POST ${API}/api/v1${AT}/guests/code`

let stand: Stand
beforeEach(async () => {
  stand = new Stand()
  stand.answers[CODE] = gone
  await stand.open(AT)
})
afterEach(() => stand.close())

describe('the code of the guests in the cabinet', () => {
  it('is asked about before it changes, and says that the screen shows the new one', async () => {
    await stand.press('code')
    expect(stand.sees('code-asking')).toContain(RU.guests_code_ask)
    await stand.press('code-no')
    expect([stand.calls(CODE), stand.has('code-asking')]).toEqual([0, false])
    await stand.press('code')
    await stand.press('code-yes')
    expect(stand.calls(CODE)).toBe(1)
    expect(stand.sees('code-said')).toBe(RU.guests_code_changed)
    expect(stand.has('code-asking')).toBe(false)
  })

  it.each([noNetwork, says({}, 500)])('says when it did not change', async (answer) => {
    stand.answers[CODE] = answer
    await stand.press('code')
    await stand.press('code-yes')
    expect(stand.sees('code-said')).toBe(RU.guests_code_failed)
    await stand.press('code') // and forgets it as the next is asked
    expect(stand.has('code-said')).toBe(false)
  })

  it('finds no party', async () => {
    stand.answers[CODE] = says({}, 404)
    await stand.press('code')
    await stand.press('code-yes')
    expect(stand.has('missing')).toBe(true)
  })

  it('learns that the party is over', async () => {
    stand.answers[CODE] = says({}, 409)
    await stand.press('code')
    await stand.press('code-yes')
    expect(stand.sees('state')).toBe(RU.ended)
    expect(stand.has('guests')).toBe(false)
  })

  it.each(['ended', 'closed'])('is not there when the party is %s', async (state) => {
    stand.answers[READ] = says({ ...PARTY, state })
    await stand.open(AT)
    expect(stand.has('guests')).toBe(false)
  })
})
