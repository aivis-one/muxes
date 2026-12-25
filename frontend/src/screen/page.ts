// The address of the screen of a party, and what stands there when there is no show.
//
// `/screen#<pass>` is the link the owner gives. The page changes the pass for a cookie no
// script can read, and its address for `/screen/<party>`: loaded again, or opened from the
// history, it goes on by the cookie. What follows `#` goes to no server.

import type { Texts } from '../texts'
import css from './page.css?inline'
import { loadPhrases } from './mc/coming'
import { mountScreen } from './screen'
import { ServerSource, WAITS_MS, type Over } from './server'

const PARTY = /^\/screen\/([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})$/

const SENTENCES: Record<Over, keyof Texts> = {
  elsewhere: 'screen_elsewhere',
  revoked: 'screen_revoked',
  deleted: 'screen_deleted',
  closed: 'music_gone',
  gone: 'screen_gone',
}

// The party the pass opens; null when it opens none. Asked until there is an answer.
async function enter(api: string, token: string, waiting: () => void): Promise<string | null> {
  for (let tries = 0; ; tries += 1) {
    try {
      const answer = await fetch(`${api}/api/v1/screens/enter`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ token }),
        credentials: 'include',
        cache: 'no-store',
      })
      if (answer.ok) {
        const { party } = (await answer.json()) as Record<string, unknown>
        if (typeof party === 'string' && PARTY.test(`/screen/${party}`)) return party
      } else if (answer.status < 500) return null
      console.warn(`the pass is not taken: ${answer.status}`)
    } catch {
      console.warn('the pass is not taken: no answer')
    }
    waiting()
    const wait = WAITS_MS[Math.min(tries, WAITS_MS.length - 1)]
    await new Promise((done) => setTimeout(done, wait))
  }
}

export async function openScreen(
  at: HTMLElement,
  api: string,
  texts: Texts,
  language: string,
): Promise<void> {
  // The cabinet that opened it has nothing to do with it.
  window.opener = null
  // Another link in the same tab is another page.
  addEventListener('hashchange', () => location.reload())
  const style = document.createElement('style')
  style.textContent = css
  document.head.append(style)

  function say(text: string, again?: () => void): void {
    const place = document.createElement('div')
    place.className = 'screen-page'
    const line = document.createElement('p')
    line.setAttribute('role', 'alert')
    line.textContent = text
    place.append(line)
    if (again) {
      const button = document.createElement('button')
      button.type = 'button'
      button.textContent = texts.screen_here
      button.addEventListener('click', again)
      place.append(button)
    }
    at.replaceChildren(place)
  }

  let phrases: ReturnType<typeof loadPhrases> | null = null
  function show(party: string): void {
    at.replaceChildren()
    const crowd = document.createElement('p')
    crowd.className = 'screen-crowded'
    crowd.setAttribute('role', 'status')
    crowd.textContent = texts.screen_crowded
    crowd.hidden = true
    const source = new ServerSource(api, party, {
      over(why) {
        screen.unmount()
        say(texts[SENTENCES[why]], why === 'elsewhere' ? () => show(party) : undefined)
      },
      crowded: (yes) => (crowd.hidden = !yes),
    })
    const screen = mountScreen(at, source, texts, (phrases ??= loadPhrases(language)))
    at.append(crowd)
  }

  const token = location.hash.slice(1)
  let party = PARTY.exec(location.pathname)?.[1] ?? null
  if (token) {
    say(texts.loading)
    party = await enter(api, token, () => say(texts.screen_network))
    history.replaceState(null, '', party ? `/screen/${party}` : '/screen')
  }
  if (party) show(party)
  else say(texts.screen_gone)
}
