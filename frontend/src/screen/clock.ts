// The time of the server, on a laptop whose own clock may be anything.
//
// Every snapshot says the server's `now` as it left. What it was on its way is not known, so
// each gives a difference "server less screen" that is too small by its journey: of several
// the greatest is the nearest to the truth. But the quartz of a laptop runs fast or slow by a
// second in some hours, and a difference of long ago is no longer true: only the last hour
// counts. With no snapshot for an hour the last that was known stays.
//
// Between snapshots `performance.now()` goes on: setting the laptop's clock does not touch it.
// But on macOS and Linux it stands while the laptop sleeps, and then the time is behind. What
// it looks like is the same for both, the laptop's clock leaps away from it, so nothing is
// concluded from a leap: a fresh snapshot is asked for.

const COUNTS_MS = 3_600_000
const LEAP_MS = 2_000

export class ServerClock {
  // by age, each greater than all after it: the first is the greatest
  private known: { at: number; ahead: number }[] = []
  private apart = Date.now() - performance.now()

  told(now: unknown): void {
    if (!Number.isFinite(now)) return
    const at = performance.now()
    const ahead = (now as number) - at
    this.known = this.known.filter((each) => at - each.at <= COUNTS_MS && each.ahead > ahead)
    this.known.push({ at, ahead })
  }

  // ms from 1970, or null before the first snapshot
  now(): number | null {
    const [best] = this.known
    return best ? performance.now() + best.ahead : null
  }

  // whether the laptop slept, or its clock was set, since this was last asked
  leapt(): boolean {
    const apart = Date.now() - performance.now()
    const leapt = Math.abs(apart - this.apart) > LEAP_MS
    this.apart = apart
    return leapt
  }
}
