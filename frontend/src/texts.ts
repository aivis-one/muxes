// The texts of the page, by language: built in, or the texts package of the
// instance over them (protocol 5.2.2).
//
// The product's languages are its built-in texts, src/texts/<language>.json --
// the same files the image gives nginx/package.js, which refuses a package of
// any other language. The container serves /texts.json from the package the
// machine mounts at /srv/texts, checked there: {<language>: {<key>: text}};
// with no package it serves {}. A text the package does not give in a
// language is the built-in text of that language, never another language's.
//
// The person's language is the first of the browser's languages the instance
// turns on, by its primary subtag; none -- the instance's default. Which
// languages are on and the default come from /config.json (./config, the
// passport through the env, protocol 5.2.2). FALLBACK_LANGUAGE is the page's
// language before that is known -- when /config.json cannot be read.
//
// A texts package that cannot be read or is refused does not stop the page:
// it keeps the built-in texts of its language (textsOrBuiltIn) and says why on
// the console.

import ru from './texts/ru.json'

export interface Texts {
  title: string
  config_error: string
  loading: string
  load_failed: string
  retry: string
  sign_in_lead: string
  sign_in: string
  sign_in_again: string
  sign_in_cancelled: string
  sign_in_later: string
  sign_in_broken: string
  cabinet: string
  no_parties: string
  sign_out: string
  sign_out_failed: string
  new_party: string
  new_party_title: string
  all_parties: string
  parties_failed: string
  party_failed: string
  party_missing: string
  upcoming: string
  live: string
  ended: string
  closed: string
  name: string
  zone: string
  starts: string
  ends: string
  time_hint: string
  zones_russia: string
  zones_other: string
  create: string
  save: string
  saved: string
  save_failed: string
  too_many: string
  too_many_again: string
  party_again: string
  remove: string
  remove_ask: string
  remove_ask_live: string
  remove_yes: string
  remove_no: string
  remove_failed: string
  name_empty: string
  name_too_long: string
  zone_unknown: string
  time_missing: string
  time_skipped: string
  start_too_far: string
  end_before_start: string
  end_too_short: string
  end_too_long: string
  end_past: string
  field_wrong: string
  remote: string
  remote_failed: string
  remote_lost: string
  remote_none: string
  remote_open: string
  remote_on: string
  remote_quiet: string
  remote_skip: string
  remote_skipping: string
  remote_alone: string
  remote_nothing_next: string
  remote_shuffle: string
  remote_shuffled: string
  remote_nothing_to_mix: string
  remote_wrong: string
  remote_look: string
  look_new_year: string
  look_neon: string
  look_golden: string
  look_plain: string
  remote_light: string
  light_show: string
  light_colours: string
  light_off: string
  remote_light_hint: string
  rehearse: string
  rehearse_hint: string
  rehearse_ask: string
  rehearse_yes: string
  rehearse_no: string
  rehearse_none: string
  rehearse_open: string
  rehearse_waiting: string
  rehearse_on: string
  rehearse_lost: string
  rehearse_midnight: string
  music: string
  music_add: string
  music_hint: string
  music_count: string
  music_room: string
  music_failed: string
  no_tracks: string
  music_kept: string
  starter_take: string
  starter_hint: string
  starter_taken: string
  starter_lacked: string
  starter_failed: string
  track_source: string
  track_license: string
  music_gone: string
  untitled: string
  track_waiting: string
  track_late: string
  track_unplayable: string
  track_silent: string
  track_short: string
  track_lost: string
  track_remove: string
  track_remove_failed: string
  file_waiting: string
  file_reading: string
  file_sending: string
  file_saving: string
  file_cancel: string
  file_hide: string
  file_leave: string
  file_empty: string
  file_too_big: string
  file_not_music: string
  file_alac: string
  file_twice: string
  file_too_many: string
  file_no_room: string
  file_broken: string
  file_unread: string
  file_over: string
  file_wrong: string
  file_at_once: string
  file_no_disk: string
  file_failed: string
  screen_start: string
  screen_now: string
  screen_next: string
  screen_full: string
  screen_ended: string
  screen_nothing: string
  screen_loading: string
  screen_network: string
  screen_no_picture: string
  screen: string
  screen_hint: string
  screen_open: string
  screen_copy: string
  screen_copied: string
  screen_by_hand: string
  screen_take_back: string
  screen_take_back_ask: string
  screen_take_back_yes: string
  screen_taken_back: string
  screen_failed: string
  screen_elsewhere: string
  screen_here: string
  screen_revoked: string
  screen_deleted: string
  screen_gone: string
  screen_crowded: string
  screen_warning: string
  midnight_soon: string
  midnight_greeting: string
  city_kaliningrad: string
  city_moscow: string
  city_samara: string
  city_yekaterinburg: string
  city_omsk: string
  city_krasnoyarsk: string
  city_irkutsk: string
  city_yakutsk: string
  city_vladivostok: string
  city_magadan: string
  city_kamchatka: string
}

export const BUILT_IN: Readonly<Record<string, Texts>> = { ru }

export const FALLBACK_LANGUAGE = 'ru'

export class TextsError extends Error {
  constructor(message: string) {
    super(message)
    this.name = 'TextsError'
  }
}

export const TEXTS_PATH = '/texts.json'

export function chooseLanguage(
  preferred: readonly string[],
  enabled: readonly string[],
  fallback: string,
): string {
  for (const tag of preferred) {
    const primary = tag.toLowerCase().split('-')[0] ?? ''
    if (enabled.includes(primary)) {
      return primary
    }
  }
  return fallback
}

function builtIn(language: string): Texts {
  const texts = BUILT_IN[language]
  if (texts === undefined) {
    throw new TextsError(`${language} is not a language of the page`)
  }
  return texts
}

export function parseTexts(raw: unknown, language: string): Texts {
  if (typeof raw !== 'object' || raw === null || Array.isArray(raw)) {
    throw new TextsError(`${TEXTS_PATH} is not a JSON object`)
  }
  const texts: Texts = { ...builtIn(language) }
  const part = (raw as Record<string, unknown>)[language]
  if (part === undefined) {
    return texts
  }
  if (typeof part !== 'object' || part === null || Array.isArray(part)) {
    throw new TextsError(`${TEXTS_PATH}: ${language} is not an object of texts`)
  }
  const given = part as Record<string, unknown>
  for (const key of Object.keys(texts) as (keyof Texts)[]) {
    const value = given[key]
    if (value === undefined) {
      continue
    }
    if (typeof value !== 'string') {
      throw new TextsError(`${TEXTS_PATH}: ${language}.${key} is not a string`)
    }
    texts[key] = value
  }
  return texts
}

export async function loadTexts(language: string, fetchFn: typeof fetch = fetch): Promise<Texts> {
  const response = await fetchFn(TEXTS_PATH, { cache: 'no-store' })
  if (!response.ok) {
    throw new TextsError(`${TEXTS_PATH} answered ${response.status}`)
  }
  let body: unknown
  try {
    body = await response.json()
  } catch {
    throw new TextsError(`${TEXTS_PATH} is not JSON`)
  }
  return parseTexts(body, language)
}

// The texts of ``language`` from /texts.json, or -- when the answer is not one
// (not 200, not JSON, not texts, no answer at all) -- its built-in texts, the
// reason given to ``report``. ``language`` is one of the page's (./config).
export async function textsOrBuiltIn(
  language: string,
  report: (message: string) => void = (message) => console.error(message),
  fetchFn: typeof fetch = fetch,
): Promise<Texts> {
  try {
    return await loadTexts(language, fetchFn)
  } catch (error: unknown) {
    const message = error instanceof Error ? error.message : String(error)
    report(`texts package not applied, built-in ${language} texts: ${message}`)
    return builtIn(language)
  }
}
