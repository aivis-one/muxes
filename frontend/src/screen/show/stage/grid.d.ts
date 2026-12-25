import type { Grid } from '../../form'

export interface Count {
  index: number
  phase: number
}

export interface Counts {
  beat: Count
  bar: Count
  phrase: Count
}

export function beatGrid(grid: Grid | null, at: number): Counts | null
