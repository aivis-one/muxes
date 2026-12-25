import jsQR from 'jsqr'
import { describe, expect, it } from 'vitest'
import { createCode, inviteOf, squaresOf } from './code'
import { layout } from './show/stage/layout.js'

const LINK = 'https://telegram.example.com/muxes_bot?start=AbCdEf123456'

describe('the code on the screen', () => {
  it.each([
    [LINK, LINK],
    ['http://telegram.example.com/x', null],
    ['javascript:alert(1)', null],
    ['https://a b', null],
    [`https://${'x'.repeat(201)}`, null],
    [null, null],
    [undefined, null],
    [5, null],
  ])('%s leads to %s', (raw, link) => {
    expect(inviteOf(raw)).toBe(link)
  })

  it('is read back by a reader that is not of the same hand', () => {
    const squares = squaresOf(LINK)
    const n = squares.length + 8
    const cell = 3
    const side = n * cell
    const picture = new Uint8ClampedArray(side * side * 4).fill(255)
    for (let y = 0; y < side; y++) {
      for (let x = 0; x < side; x++) {
        const dark = squares[Math.floor(y / cell) - 4]?.[Math.floor(x / cell) - 4]
        if (dark) picture.fill(0, (y * side + x) * 4, (y * side + x) * 4 + 3)
      }
    }
    expect(jsQR(picture, side, side)?.data).toBe(LINK)
  })

  it('is there with its words while there is a link', () => {
    const root = document.createElement('div')
    const code = createCode(root, 'words <b>')
    const place = root.querySelector('.screen-code') as HTMLElement
    expect(place.hidden).toBe(true)
    code.show(LINK)
    expect(place.hidden).toBe(false)
    expect(place.querySelector('p')?.textContent).toBe('words <b>')
    const canvas = place.querySelector('canvas') as HTMLCanvasElement
    expect(canvas.width).toBe(squaresOf(LINK).length + 8)
    code.show(null)
    expect(place.hidden).toBe(true)
  })

  it.each([
    [1280, 720],
    [1920, 1080],
    [1024, 768],
    [2560, 1080],
    [768, 1024],
  ])('lies apart from the bubble and within the screen at %dx%d', (width, height) => {
    const { bubble, code } = layout(width, height)
    expect(bubble.y + bubble.h).toBeLessThanOrEqual(code.y)
    expect(code.x + code.w).toBeLessThan(width)
    expect(code.y + code.h).toBeLessThan(height)
  })
})
