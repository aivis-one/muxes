// What came out of the loudspeakers, by tenths of a second. Two things look alike and are not
// the same: a hole in the sound comes here as silence, samples of nothing; a part that the
// busy machine did not hand to the recorder does not come at all, and the clock of the sound
// says so. The first is a fault. Of the second nothing is said, unless there is much of it.

export interface Part {
  at: number // the frame of the sound it begins with
  samples: ArrayLike<number>
}

const LEAST_KNOWN = 0.9 // of all the tenths
const LONGEST_UNKNOWN = 4 // tenths together
const HOLE_DB = -6 // a tenth so far under the level is a hole
const DIP_DB = -3 // and a second so far under it is a dip of the fade
const LOUD_DB = 2

export const db = (energy: number): number => 10 * Math.log10(Math.max(energy, 1e-12))

// The energy of each tenth, or null for one that was hardly handed over; with a pitch, of
// that pitch alone.
export function tenthsOf(parts: Part[], rate: number, pitch?: number): (number | null)[] {
  const start = parts[0]?.at ?? 0
  const last = parts.at(-1)
  const size = rate / 10
  const length = Math.floor(((last?.at ?? 0) + (last?.samples.length ?? 0) - start) / size)
  const sums = new Float64Array(length)
  const counts = new Float64Array(length)
  const [cosine, sine] = [new Float64Array(length), new Float64Array(length)]
  for (const { at, samples } of parts) {
    for (let i = 0; i < samples.length; i++) {
      const tenth = Math.floor((at - start + i) / size)
      if (tenth >= length) break
      sums[tenth]! += samples[i]! * samples[i]!
      if (pitch) {
        const turn = (2 * Math.PI * pitch * (at + i)) / rate
        cosine[tenth]! += samples[i]! * Math.cos(turn)
        sine[tenth]! += samples[i]! * Math.sin(turn)
      }
      counts[tenth]!++
    }
  }
  return Array.from(sums, (sum, i) => {
    if (counts[i]! < size / 4) return null
    if (!pitch) return sum / counts[i]!
    return (2 * (cosine[i]! ** 2 + sine[i]! ** 2)) / counts[i]! ** 2
  })
}

// What is wrong with a sound that is to be at `level` dB from its first tenth to its last.
export function faults(tenths: (number | null)[], level: number): string[] {
  const found: string[] = []
  const known = tenths.filter((energy) => energy !== null).length
  if (known < tenths.length * LEAST_KNOWN) found.push(`only ${known} of ${tenths.length} tenths`)
  let unknown = 0
  tenths.forEach((energy, i) => {
    unknown = energy === null ? unknown + 1 : 0
    if (unknown === LONGEST_UNKNOWN + 1) found.push(`nothing known at ${i / 10} s`)
    if (energy !== null && db(energy) < level + HOLE_DB) found.push(`a hole at ${i / 10} s`)
    const second = tenths.slice(i, i + 10).filter((each) => each !== null)
    if (i + 10 > tenths.length || second.length < 5) return
    const heard = db(second.reduce((a, b) => a + b) / second.length) - level
    if (heard < DIP_DB) found.push(`${heard.toFixed(1)} dB in the second from ${i / 10} s`)
    if (heard > LOUD_DB) found.push(`+${heard.toFixed(1)} dB in the second from ${i / 10} s`)
  })
  return found
}
