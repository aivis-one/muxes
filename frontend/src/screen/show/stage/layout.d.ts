export interface Rect {
  x: number
  y: number
  w: number
  h: number
}

export function layout(
  width: number,
  height: number,
): { u: number; mc: Rect; now: Rect; bubble: Rect; code: Rect }
