// The types of nginx/package.js for the TypeScript that imports it (its tests,
// or a build of another product that applies a package at build time).

export interface Checked {
  problems: string[]
}

export interface Skin extends Checked {
  css: string
}

export interface PackageTexts extends Checked {
  texts: Record<string, Record<string, string>>
  phrases: Record<string, PackagePhrases>
}

export interface PackagePhrases {
  untitled: string
  all: {
    section: 'track' | 'order' | 'between' | 'near' | 'after'
    line: string
    bold: boolean
    winter: boolean
    drink: boolean
    spare: boolean
  }[]
}

export interface NginxRequest {
  headersOut: Record<string, string>
  return(status: number, body: string): void
  error(message: string): void
}

// Where answers are kept between requests: nginx's shared dictionary.
export interface PackageCache {
  get(key: string): string | undefined
  set(key: string, value: string): unknown
}

declare const primer: {
  checkSkin(dir: string): Skin
  checkTexts(dir: string, rules?: string): PackageTexts
  serveSkin(r: NginxRequest, dir: string, cache?: PackageCache): void
  serveTexts(r: NginxRequest, dir: string, rules?: string, cache?: PackageCache): void
  servePhrases(r: NginxRequest, dir: string, rules?: string, cache?: PackageCache): void
  skinCss(r: NginxRequest): void
  textsJson(r: NginxRequest): void
  phrasesJson(r: NginxRequest): void
}

export default primer
