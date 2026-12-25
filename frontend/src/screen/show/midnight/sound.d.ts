import type { WayOut } from '../audio/out.js'
import type { Parts } from './scene.js'

export function createSound(way: () => WayOut | null): Parts['sound'] & { burst(): void }
