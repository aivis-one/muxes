// Sounds made on the fly: there is no music of anybody in the repository.

const RATE = 44_100

export function wav(samples: Float32Array, rate = RATE): Buffer {
  const file = Buffer.alloc(44 + samples.length * 2)
  file.write('RIFF', 0)
  file.writeUInt32LE(36 + samples.length * 2, 4)
  file.write('WAVEfmt ', 8)
  file.writeUInt32LE(16, 16)
  file.writeUInt16LE(1, 20)
  file.writeUInt16LE(1, 22)
  file.writeUInt32LE(rate, 24)
  file.writeUInt32LE(rate * 2, 28)
  file.writeUInt16LE(2, 32)
  file.writeUInt16LE(16, 34)
  file.write('data', 36)
  file.writeUInt32LE(samples.length * 2, 40)
  samples.forEach((value, i) => {
    file.writeInt16LE(Math.round(Math.max(-1, Math.min(1, value)) * 32767), 44 + i * 2)
  })
  return file
}

export interface Noise {
  seconds: number // of the sound
  db: number // its RMS
  seed: number
  before?: number // silence round it, seconds
  after?: number
}

// Pink noise: as wide as music is.
export function noise({ seconds, db, seed, before = 0, after = 0 }: Noise): Buffer {
  const sound = new Float32Array(seconds * RATE)
  let state = seed
  let [a, b, c, sum] = [0, 0, 0, 0]
  for (let i = 0; i < sound.length; i++) {
    state = (state * 48271) % 2147483647
    const white = state / 1073741823.5 - 1
    a = 0.99765 * a + white * 0.099046
    b = 0.963 * b + white * 0.2965164
    c = 0.57 * c + white * 1.0526913
    const value = a + b + c + white * 0.1848
    sound[i] = value
    sum += value * value
  }
  const gain = 10 ** (db / 20) / Math.sqrt(sum / sound.length)
  const all = new Float32Array((before + seconds + after) * RATE)
  all.set(
    sound.map((value) => value * gain),
    before * RATE,
  )
  return wav(all)
}

export function tone(pitch: number, seconds: number, db: number): Buffer {
  const top = 10 ** (db / 20) * Math.SQRT2
  return wav(
    Float32Array.from({ length: seconds * RATE }, (_, i) => {
      return top * Math.sin((2 * Math.PI * pitch * i) / RATE)
    }),
  )
}
