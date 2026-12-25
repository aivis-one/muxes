import type { Parts } from './scene.js'

export interface Words {
  soon: string
  greeting: string
}

export function createView(screen: HTMLElement, words: Words): Parts['view']
