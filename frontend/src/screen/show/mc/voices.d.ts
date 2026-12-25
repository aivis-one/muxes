export interface Voice {
  readonly base: number
}
export interface Syllable {
  at: number
  length: number
}

export const VOICE: Voice
export function speech(text: string, voice: Voice, longest: number): Syllable[]
export function speak(
  context: BaseAudioContext,
  destination: AudioNode,
  list: Syllable[],
  voice: Voice,
  start: number,
): { duration: number; stop(when?: number): void }
