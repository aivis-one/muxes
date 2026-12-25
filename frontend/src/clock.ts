// Zones and hours as they are shown. Nothing is counted here: the hours come from
// the API by the clock of the party's place, and are only written in words.

import type { Texts } from './texts'

// The zones of Russia, from the west to the east, by the cities people name them by.
const RUSSIA: readonly (readonly [string, keyof Texts])[] = [
  ['Europe/Kaliningrad', 'city_kaliningrad'],
  ['Europe/Moscow', 'city_moscow'],
  ['Europe/Samara', 'city_samara'],
  ['Asia/Yekaterinburg', 'city_yekaterinburg'],
  ['Asia/Omsk', 'city_omsk'],
  ['Asia/Krasnoyarsk', 'city_krasnoyarsk'],
  ['Asia/Irkutsk', 'city_irkutsk'],
  ['Asia/Yakutsk', 'city_yakutsk'],
  ['Asia/Vladivostok', 'city_vladivostok'],
  ['Asia/Magadan', 'city_magadan'],
  ['Asia/Kamchatka', 'city_kamchatka'],
]

export interface Zone {
  id: string
  label: string
}

export const language = () => document.documentElement.lang || 'ru'

export function browserZone(): string {
  return new Intl.DateTimeFormat().resolvedOptions().timeZone
}

// The browser's own name of a zone: a country or a city, in the page's language as
// far as the browser has it. A zone it does not know keeps its id.
export function zoneLabel(id: string, texts: Texts): string {
  const known = RUSSIA.find(([each]) => each === id)
  if (known) {
    return texts[known[1]]
  }
  try {
    const parts = new Intl.DateTimeFormat(language(), {
      timeZone: id,
      timeZoneName: 'shortGeneric',
    }).formatToParts()
    return parts.find((part) => part.type === 'timeZoneName')?.value ?? id
  } catch {
    return id
  }
}

// What there is to choose from: Russia first, then all the browser knows, `chosen`
// among them whether it does or not.
export function zones(chosen: string, texts: Texts): { russia: Zone[]; other: Zone[] } {
  const russia = RUSSIA.map(([id, key]) => ({ id, label: texts[key] }))
  const known = new Set(Intl.supportedValuesOf?.('timeZone') ?? [])
  if (chosen) {
    known.add(chosen)
  }
  for (const { id } of russia) {
    known.delete(id)
  }
  const other = [...known].map((id) => ({ id, label: zoneLabel(id, texts) }))
  return { russia, other: other.sort((a, b) => a.label.localeCompare(b.label, language())) }
}

function inWords(clock: string, more: Intl.DateTimeFormatOptions): string {
  const shown = new Date(`${clock}:00Z`)
  const year =
    shown.getUTCFullYear() === new Date().getFullYear() ? {} : { year: 'numeric' as const }
  return new Intl.DateTimeFormat(language(), {
    ...year,
    timeZone: 'UTC',
    day: 'numeric',
    month: 'long',
    ...more,
  }).format(shown)
}

// `2026-12-31T22:00` in words; the year when it is not this one.
export function clockInWords(clock: string): string {
  return inWords(clock, { hour: '2-digit', minute: '2-digit' })
}

// The same as a term: the day, then the hour after a comma.
export function termInWords(clock: string): string {
  return `${inWords(clock, {})}, ${clock.slice(11)}`
}
