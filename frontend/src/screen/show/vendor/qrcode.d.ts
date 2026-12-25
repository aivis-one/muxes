export interface Code {
  addData(text: string): void
  make(): void
  getModuleCount(): number
  isDark(row: number, column: number): boolean
}

// `size` 0: as small as the text lets it be.
export function qrcode(size: number, correction: 'L' | 'M' | 'Q' | 'H'): Code
