import type { Parts } from './scene.js'

export function createCheer(
  flies: readonly unknown[],
  log: (error: unknown) => void,
): Parts['cheer']
