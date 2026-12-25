import type { Parts } from './scene.js'

export function createSound(context: () => AudioContext | null): Parts['sound'] & { burst(): void }
