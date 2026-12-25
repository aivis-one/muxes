// From aivis-one/DJMUXES@822ef83: show/stage/hud.js (its bubble)
// The words over the picture: beside the fly, as large as the place lets them be. They have
// names of tracks in them, text of other people: textContent and nothing else.

import type { Rect } from '../show/stage/layout.js'

const LEAST_PX = 8

// The largest letters with which the text fits the box; a letter is taken as 0.6 of its size
// wide. A word of up to 18 letters is not cut.
export function fitFont(letters: number, width: number, height: number, longest: number): number {
  let size = Math.floor(Math.min(height * 0.25, width / (Math.min(longest, 18) * 0.66)))
  const lines = (): number => Math.ceil(letters / Math.max(1, Math.floor(width / (size * 0.6))))
  while (size > LEAST_PX && lines() * size * 1.2 > height) size--
  return size
}

export interface Bubble {
  say(text: string): void
  hush(): void
  arrange(rect: Rect, u: number): void
}

export function createBubble(root: HTMLElement): Bubble {
  const place = document.createElement('div')
  place.className = 'screen-bubble'
  place.hidden = true
  const speech = document.createElement('div')
  speech.className = 'screen-speech'
  const words = document.createElement('p')
  words.className = 'screen-words'
  words.setAttribute('role', 'status')
  speech.append(words)
  place.append(speech)
  root.append(place)
  let at: { rect: Rect; u: number } | null = null

  function fit(): void {
    if (!at || place.hidden) return
    const { w, h } = at.rect
    const letters = (text: string): number => Array.from(text).length
    const text = words.textContent
    let size = fitFont(letters(text), w * 0.88, h * 0.76, Math.max(...text.split(' ').map(letters)))
    words.style.fontSize = `${size}px`
    // capitals and signs are wider than their count says: the real height decides
    while (size > LEAST_PX && words.offsetHeight > h - 3.6 * at.u) {
      words.style.fontSize = `${--size}px`
    }
  }

  return {
    say(text) {
      words.textContent = text
      place.hidden = false
      fit()
    },
    hush() {
      place.hidden = true
      words.textContent = ''
    },
    arrange(rect, u) {
      at = { rect, u }
      const { x, y, w, h } = rect
      Object.assign(place.style, {
        left: `${x}px`,
        top: `${y}px`,
        width: `${w}px`,
        height: `${h}px`,
      })
      fit()
    },
  }
}
