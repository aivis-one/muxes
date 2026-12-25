// From aivis-one/DJMUXES@822ef83: show/stage/hud.js (the code)
// The code on the screen: a guest points a telephone at it and comes to the bot. It stands
// where the donor has it, below the fly that leads and beside it, away from her bubble.
//
// One dot of the canvas is one square of the code, and the browser draws the squares large
// with their edges sharp: the size on the screen is that of the place, to the pixel.
//
// The words under it are one line, whatever the font of the laptop is: they are made smaller
// until they are no wider than the code. The code gives them none of its place.

import { qrcode } from './show/vendor/qrcode.js'
import type { Rect } from './show/stage/layout.js'

const LEAST_PX = 6
const QUIET = 4 // squares of white round it: a telephone needs them

// only an address of the web becomes a code
export const inviteOf = (raw: unknown): string | null =>
  typeof raw === 'string' && /^https:\/\/\S{1,200}$/.test(raw) ? raw : null

export function squaresOf(link: string): boolean[][] {
  const code = qrcode(0, 'M')
  code.addData(link)
  code.make()
  const n = code.getModuleCount()
  return Array.from({ length: n }, (_, row) =>
    Array.from({ length: n }, (_, column) => code.isDark(row, column)),
  )
}

export interface GuestCode {
  show(link: string | null): void
  arrange(place: Rect): void
}

export function createCode(root: HTMLElement, words: string): GuestCode {
  const place = document.createElement('div')
  place.className = 'screen-code'
  place.hidden = true
  const canvas = document.createElement('canvas')
  canvas.setAttribute('role', 'img')
  canvas.setAttribute('aria-label', words)
  const label = document.createElement('p')
  label.textContent = words
  place.append(canvas, label)
  root.append(place)
  let shown: string | null = null

  function draw(link: string): void {
    const squares = squaresOf(link)
    canvas.width = canvas.height = squares.length + 2 * QUIET
    const pen = canvas.getContext('2d')
    if (!pen) return
    pen.fillStyle = '#fff'
    pen.fillRect(0, 0, canvas.width, canvas.height)
    pen.fillStyle = '#000'
    squares.forEach((row, y) =>
      row.forEach((dark, x) => dark && pen.fillRect(x + QUIET, y + QUIET, 1, 1)),
    )
  }

  // Of a place that is hidden there is nothing to measure.
  function fit(): void {
    label.style.fontSize = ''
    if (label.scrollWidth <= label.clientWidth) return
    let size = parseFloat(getComputedStyle(label).fontSize)
    size *= label.clientWidth / label.scrollWidth
    label.style.fontSize = `${size}px`
    // letters do not shrink evenly: what is seen decides
    while (label.scrollWidth > label.clientWidth && size > LEAST_PX) {
      size -= 0.25
      label.style.fontSize = `${size}px`
    }
  }

  return {
    show(link) {
      const appears = place.hidden && link !== null
      place.hidden = link === null
      if (appears) fit()
      if (link === shown) return
      shown = link
      if (link !== null) draw(link)
    },
    arrange({ x, y, w, h }) {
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
