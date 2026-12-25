import type { Parts } from './scene.js'

export function createSky(
  screen: HTMLElement,
  mayBurst: () => boolean,
  onBurst: () => void,
): Parts['sky']
