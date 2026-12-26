import { afterEach, beforeEach, expect, it } from 'vitest'
import { dress } from './dress'

// The page of the specs has no sheets of a script: what Chrome does with them is for the probes.
beforeEach(() => {
  Object.defineProperty(document, 'adoptedStyleSheets', {
    configurable: true,
    writable: true,
    value: [],
  })
})
afterEach(() => Reflect.deleteProperty(document, 'adoptedStyleSheets'))

it('puts a style on, the later over the former, and takes off its own alone', () => {
  const [first, second] = [dress('p { margin: 0 }'), dress('p { margin: 1px }')]
  expect(document.adoptedStyleSheets).toHaveLength(2)
  const kept = document.adoptedStyleSheets[1]
  first()
  first()
  expect(document.adoptedStyleSheets).toEqual([kept])
  expect(document.querySelector('style')).toBeNull()
  second()
  expect(document.adoptedStyleSheets).toEqual([])
})
