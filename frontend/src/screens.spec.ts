import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { API, AT, gone, noNetwork, PARTY, READ, RU, says, settled, Stand } from './standin'

const GIVE = `POST ${API}/api/v1${AT}/screens`
const BACK = `DELETE ${API}/api/v1${AT}/screens`
const TOKEN = 'an-invented-pass'

let stand: Stand
let tab: { location: { replace: (to: string) => void }; close: () => void }
let went: string[]
let closed: number
let copied: string[]
let copying: () => Promise<void>

beforeEach(async () => {
  stand = new Stand()
  stand.answers[GIVE] = says({ token: TOKEN }, 201)
  stand.answers[BACK] = gone
  went = []
  closed = 0
  copied = []
  copying = async () => {}
  tab = { location: { replace: (to) => went.push(to) }, close: () => (closed += 1) }
  vi.spyOn(window, 'open').mockImplementation(() => tab as unknown as Window)
  vi.stubGlobal('navigator', {
    ...navigator,
    clipboard: { writeText: async (text: string) => (await copying(), copied.push(text)) },
  })
  await stand.open(AT)
})
afterEach(() => stand.close())

const link = `${window.location.origin}/screen#${TOKEN}`
const byHand = (): string | undefined =>
  (stand.page?.find('[data-test="screen-link"] input').element as HTMLInputElement | undefined)
    ?.value

describe('the screen in the cabinet', () => {
  it('opens in a tab of its own, made by the press itself', async () => {
    let answer: (said: Response) => void = () => {}
    stand.answers[GIVE] = () => new Promise((done) => (answer = done))
    await stand.press('screen-open')
    expect(window.open).toHaveBeenCalledOnce() // before any answer
    expect(went).toEqual([])
    answer(says({ token: TOKEN }, 201)())
    await settled()
    expect(went).toEqual([link])
    expect(stand.page?.html()).not.toContain(TOKEN)
  })

  it('is shown as a link when the browser opens no tab', async () => {
    vi.mocked(window.open).mockReturnValue(null)
    await stand.press('screen-open')
    expect(byHand()).toBe(link)
  })

  it('leaves no empty tab when there is no pass', async () => {
    stand.answers[GIVE] = noNetwork
    await stand.press('screen-open')
    expect([went, closed]).toEqual([[], 1])
    expect(stand.sees('screen-wrong')).toBe(RU.screen_failed)
  })

  it('is copied as a link, and says so', async () => {
    await stand.press('screen-copy')
    expect(copied).toEqual([link])
    expect(stand.sees('screen-said')).toBe(RU.screen_copied)
    expect(stand.has('screen-link')).toBe(false)
  })

  it('shows the link to be copied by hand when Safari does not copy it', async () => {
    copying = () => Promise.reject(new DOMException('', 'NotAllowedError'))
    await stand.press('screen-copy')
    expect(byHand()).toBe(link)
    expect(stand.has('screen-said')).toBe(false)
    copying = async () => {}
    await stand.press('screen-copy') // and hides it when it does
    expect(stand.has('screen-link')).toBe(false)
  })

  it('asks before the links are taken back, and says that the music stops', async () => {
    await stand.press('screen-back')
    expect(stand.sees('screen-asking')).toContain(RU.screen_take_back_ask)
    expect(RU.screen_take_back_ask).toContain('остановится')
    await stand.press('screen-back-no')
    expect([stand.calls(BACK), stand.has('screen-asking')]).toEqual([0, false])
    await stand.press('screen-back')
    await stand.press('screen-back-yes')
    expect(stand.calls(BACK)).toBe(1)
    expect(stand.sees('screen-said')).toBe(RU.screen_taken_back)
    expect(stand.has('screen-asking')).toBe(false)
  })

  it('says when they were not taken back', async () => {
    stand.answers[BACK] = says({}, 500)
    await stand.press('screen-back')
    await stand.press('screen-back-yes')
    expect(stand.has('screen-said')).toBe(false)
    expect(stand.sees('screen-wrong')).toBe(RU.screen_failed)
  })

  it.each(['screen-open', 'screen-copy'])('%s finds no party', async (button) => {
    stand.answers[GIVE] = says({}, 404)
    await stand.press(button)
    expect(stand.has('missing')).toBe(true)
  })

  it('is not there when the music is gone', async () => {
    stand.answers[READ] = says({ ...PARTY, state: 'closed' })
    await stand.open(AT)
    expect(stand.has('screen')).toBe(false)
  })
})
