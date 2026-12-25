import { describe, expect, it, vi } from 'vitest'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import {
  BUILT_IN,
  FALLBACK_LANGUAGE,
  TEXTS_PATH,
  TextsError,
  chooseLanguage,
  loadTexts,
  parseTexts,
  textsOrBuiltIn,
} from './texts'

function answer(status: number, body: string): typeof fetch {
  return vi.fn(async () => new Response(body, { status })) as unknown as typeof fetch
}

describe('the built-in texts', () => {
  it('are Russian alone, with every key', () => {
    expect(BUILT_IN).toEqual({
      ru: {
        title: 'Вечеринка',
        config_error:
          'Страница не настроена. Попробуйте позже или напишите тому, кто дал вам ссылку.',
        loading: 'Загружаем…',
        load_failed: 'Не получилось открыть кабинет. Проверьте интернет и попробуйте ещё раз.',
        retry: 'Повторить',
        sign_in_lead: 'Войдите, чтобы устроить свою вечеринку.',
        sign_in: 'Войти через Telegram',
        sign_in_again: 'Вход не завершён. Нажмите кнопку ещё раз.',
        sign_in_cancelled: 'Вы отменили вход. Можно попробовать снова.',
        sign_in_later: 'Сейчас войти не получается. Попробуйте через минуту.',
        sign_in_broken: 'Вход не работает, и это наша ошибка. Попробуйте позже.',
        cabinet: 'Ваш кабинет',
        no_parties: 'Вечеринок пока нет',
        sign_out: 'Выйти',
        sign_out_failed: 'Не получилось выйти. Попробуйте ещё раз.',
        new_party: 'Создать вечеринку',
        new_party_title: 'Новая вечеринка',
        all_parties: 'Все вечеринки',
        parties_failed:
          'Не получилось загрузить вечеринки. Проверьте интернет и попробуйте ещё раз.',
        party_failed: 'Не получилось загрузить вечеринку. Проверьте интернет и попробуйте ещё раз.',
        party_missing: 'Такой вечеринки нет',
        upcoming: 'Предстоит',
        live: 'Идёт',
        ended: 'Кончилась',
        closed: 'Кончилась',
        name: 'Название',
        zone: 'Часовой пояс',
        starts: 'Начало',
        ends: 'Конец',
        time_hint: 'Время — по часам того места, где вечеринка.',
        zones_russia: 'Россия',
        zones_other: 'Другие',
        create: 'Создать',
        save: 'Сохранить',
        saved: 'Сохранено',
        save_failed: 'Не получилось сохранить. Проверьте интернет и попробуйте ещё раз.',
        too_many:
          'У вас уже 20 вечеринок, которые не кончились. Удалите лишнюю, чтобы создать новую.',
        too_many_again:
          'У вас уже 20 вечеринок, которые не кончились. Удалите лишнюю, чтобы провести эту ещё раз.',
        party_again:
          'Вечеринка кончилась. Чтобы провести её ещё раз с этой музыкой, поставьте новые начало и конец.',
        remove: 'Удалить вечеринку',
        remove_ask: 'Удалить вечеринку насовсем? Вернуть её будет нельзя.',
        remove_ask_live:
          'Вечеринка сейчас идёт. Удалить её насовсем? Она прервётся, и вернуть её будет нельзя.',
        remove_yes: 'Удалить насовсем',
        remove_no: 'Оставить',
        remove_failed: 'Не получилось удалить. Проверьте интернет и попробуйте ещё раз.',
        name_empty: 'Назовите вечеринку.',
        name_too_long: 'Не длиннее 80 знаков.',
        zone_unknown: 'Выберите пояс из списка.',
        time_missing: 'Укажите дату и время.',
        time_skipped: 'В этот день такого часа нет: часы переводят вперёд. Выберите другое время.',
        start_too_far: 'Начало — не позже чем через год.',
        end_before_start: 'Конец должен быть позже начала.',
        end_too_short: 'Вечеринка длится хотя бы час.',
        end_too_long: 'Вечеринка длится не больше суток.',
        end_past: 'Это время уже прошло.',
        field_wrong: 'Проверьте это поле.',
        remote: 'Пульт',
        remote_failed: 'Не получилось загрузить пульт. Проверьте интернет и попробуйте ещё раз.',
        remote_lost: 'Нет связи. Пробуем снова…',
        remote_none: 'Экран не подключён',
        remote_open: 'Экран открыт. Нажмите на нём «Начать шоу».',
        remote_on: 'Экран подключён',
        remote_quiet: 'Сейчас ничего не играет',
        remote_skip: 'Пропустить',
        remote_skipping: 'Переключаем…',
        remote_alone: 'Трек один, он начнётся заново.',
        remote_nothing_next: 'Дальше играть нечего. Добавьте музыку.',
        remote_shuffle: 'Перемешать',
        remote_shuffled: 'Готово: дальше будет другой порядок.',
        remote_nothing_to_mix: 'Мешать нечего: нужно больше треков.',
        remote_wrong: 'Команда могла не дойти. Проверьте интернет и посмотрите, что играет.',
        remote_look: 'Вид',
        look_new_year: 'Новый год',
        look_neon: 'Неон',
        look_golden: 'Золото',
        look_plain: 'Простой',
        remote_light: 'Свет',
        light_show: 'Клуб',
        light_colours: 'Цветомузыка',
        light_off: 'Спокойный',
        remote_light_hint:
          '«Спокойный» — без лучей и вспышек, свет едва меняется. В полночь салют будет при любом свете.',
        rehearse: 'Репетиция полуночи',
        rehearse_hint: 'Экран сыграет сцену полуночи прямо сейчас.',
        rehearse_ask: 'Музыка затихнет примерно на полминуты. Начать?',
        rehearse_yes: 'Начать',
        rehearse_no: 'Не надо',
        rehearse_none: 'Репетиция идёт на экране, а он не подключён.',
        rehearse_open: 'Сначала нажмите на экране «Начать шоу».',
        rehearse_waiting: 'Отправляем на экран…',
        rehearse_on: 'Репетиция идёт на экране.',
        rehearse_lost: 'Не дошло до экрана. Проверьте, что он на связи, и попробуйте ещё раз.',
        rehearse_midnight: 'Скоро настоящая полночь, репетиция не нужна.',
        music: 'Музыка',
        music_add: 'Добавить музыку',
        music_hint:
          'MP3, M4A, AAC, FLAC, WAV, OGG или OPUS, до 50 МБ каждый. Можно выбрать сразу много файлов.',
        music_count: 'Треков: {count} из {most}',
        music_room: 'Занято {used} из {room} на все ваши вечеринки',
        music_failed:
          'Не получилось загрузить список музыки. Проверьте интернет и попробуйте ещё раз.',
        no_tracks: 'Музыки пока нет',
        music_kept: 'Музыка хранится до {until}.',
        starter_take: 'Взять стартовый набор',
        starter_hint: 'Готовая музыка, если своих файлов нет. Ещё не взято треков: {count}.',
        starter_taken: 'Стартовый набор взят.',
        starter_lacked:
          'Не хватило мест, не добавлено треков: {count}. На вечеринке может быть {most}.',
        starter_failed: 'Не получилось взять набор. Проверьте интернет и попробуйте ещё раз.',
        track_source: 'Источник',
        track_license: 'Лицензия',
        music_gone: 'Музыка удалена: после вечеринки прошло 7 дней.',
        untitled: 'Без названия',
        track_waiting: 'Готовим…',
        track_late: 'Готовим дольше обычного. Можно удалить трек и загрузить его ещё раз.',
        track_unplayable: 'Не играется: файл испорчен. Удалите его и загрузите другой.',
        track_silent: 'В этом файле не слышно звука. Удалите его и загрузите другой.',
        track_short: 'Звука меньше пяти секунд. Удалите его и загрузите другой.',
        track_lost: 'Файл пропал. Удалите трек и загрузите его ещё раз.',
        track_remove: 'Удалить',
        track_remove_failed: 'Не получилось удалить трек. Проверьте интернет и попробуйте ещё раз.',
        file_waiting: 'Ждёт очереди',
        file_reading: 'Готовим',
        file_sending: 'Загружаем',
        file_saving: 'Сохраняем',
        file_cancel: 'Отменить',
        file_hide: 'Скрыть',
        file_leave: 'Музыка ещё загружается. Если уйти, загрузка прервётся. Уйти?',
        file_empty: 'Файл пустой.',
        file_too_big: 'Файл больше 50 МБ.',
        file_not_music: 'Это не музыка. Подойдут MP3, M4A, AAC, FLAC, WAV, OGG и OPUS.',
        file_alac: 'Это M4A в формате ALAC, браузер его не играет. Сохраните трек в AAC или MP3.',
        file_twice: 'Этот трек уже есть на вечеринке.',
        file_too_many:
          'На вечеринке может быть 200 треков, и мест не осталось. Удалите лишний, чтобы добавить этот.',
        file_no_room: 'Не хватает места: на все ваши вечеринки — 10 ГБ. Удалите лишнюю музыку.',
        file_broken: 'Файл дошёл не целиком. Попробуйте ещё раз.',
        file_unread: 'Не получилось прочитать файл. Выберите его ещё раз.',
        file_over: 'Вечеринка кончилась, добавить музыку нельзя.',
        file_wrong: 'Этот файл не подошёл.',
        file_at_once: 'Ждёт: разом загружаются 8 файлов',
        file_no_disk:
          'На сервере кончается место, новые файлы пока не принимаются. Попробуйте позже.',
        file_failed: 'Не получилось загрузить. Проверьте интернет и попробуйте ещё раз.',
        screen_start: 'Начать шоу',
        screen_now: 'Сейчас играет',
        screen_next: 'Дальше',
        screen_full: 'На весь экран',
        screen_ended: 'Вечеринка кончилась. Спасибо, что были с нами!',
        screen_nothing: 'Треков пока нет. Добавьте музыку в кабинете.',
        screen_loading: 'Загружаем музыку…',
        screen_network: 'Нет связи. Пробуем снова…',
        screen_no_picture: 'Картинка не запустилась. Музыка на месте!',
        screen: 'Экран',
        screen_hint:
          'Откройте экран на ноутбуке у колонок: там заиграет музыка. Для другого ноутбука скопируйте ссылку.',
        screen_open: 'Открыть экран',
        screen_copy: 'Скопировать ссылку',
        screen_copied: 'Ссылка скопирована. Откройте её в Chrome на ноутбуке у колонок.',
        screen_by_hand: 'Скопируйте ссылку сами:',
        screen_take_back: 'Отозвать ссылки',
        screen_take_back_ask:
          'Отозвать все ссылки на экран? Тот, что сейчас играет, остановится, и музыка смолкнет. Потом откройте экран заново.',
        screen_take_back_yes: 'Отозвать и остановить',
        screen_taken_back: 'Ссылки отозваны, все экраны закрыты.',
        screen_failed: 'Не получилось. Проверьте интернет и попробуйте ещё раз.',
        screen_elsewhere: 'Шоу идёт на другом экране.',
        screen_here: 'Открыть здесь',
        screen_revoked: 'Ссылку на этот экран отозвали. Откройте экран из кабинета заново.',
        screen_deleted: 'Вечеринку удалили.',
        screen_gone: 'Ссылка на экран не действует. Откройте экран из кабинета заново.',
        screen_crowded: 'Открыто слишком много экранов этой вечеринки. Закройте лишние.',
        screen_warning:
          'Осторожно: на экране мигает свет. Людям с эпилепсией это может быть опасно, предупредите гостей.',
        midnight_soon: 'До Нового года',
        midnight_greeting: 'С Новым годом!',
        city_kaliningrad: 'Калининград',
        city_moscow: 'Москва',
        city_samara: 'Самара',
        city_yekaterinburg: 'Екатеринбург',
        city_omsk: 'Омск',
        city_krasnoyarsk: 'Красноярск',
        city_irkutsk: 'Иркутск',
        city_yakutsk: 'Якутск',
        city_vladivostok: 'Владивосток',
        city_magadan: 'Магадан',
        city_kamchatka: 'Камчатка',
      },
    })
    expect(FALLBACK_LANGUAGE).toBe('ru')
  })
})

describe('the languages of the product', () => {
  // primer.yaml declares what the built-in texts are: the machine checks an
  // instance's languages against the file, the page against its texts
  it('are its built-in texts, as primer.yaml declares them', () => {
    // vitest runs in frontend/, the package's root (vitest.config.ts)
    const file = join(process.cwd(), '..', 'primer.yaml')
    const line = readFileSync(file, 'utf-8')
      .split('\n')
      .find((text) => text.startsWith('languages:'))
    const declared = (line ?? '').replace(/#.*$/, '').match(/\[(.*)\]/)?.[1] ?? ''
    expect(declared.split(',').map((code) => code.trim())).toEqual(Object.keys(BUILT_IN))
  })
})

describe('chooseLanguage', () => {
  // the person's language: the first of the browser's the instance turns on,
  // by its primary subtag; none -- the instance's default
  it.each([
    [['ru-RU', 'en'], ['en', 'ru'], 'en', 'ru'],
    [['de', 'RU'], ['en', 'ru'], 'en', 'ru'],
    [['en-GB', 'ru'], ['en', 'ru'], 'ru', 'en'],
    [['de', 'fr'], ['en', 'ru'], 'ru', 'ru'],
    [[], ['en', 'ru'], 'ru', 'ru'],
    // a language of the product the instance does not turn on is not taken
    [['ru-RU', 'en'], ['en'], 'en', 'en'],
    [['ru'], ['en'], 'en', 'en'],
    // the first turned on wins, in the browser's order, not the instance's
    [['en', 'ru'], ['ru', 'en'], 'ru', 'en'],
  ])('%j of %j, default %s -> %s', (preferred, enabled, fallback, language) => {
    expect(chooseLanguage(preferred, enabled, fallback)).toBe(language)
  })
})

describe('parseTexts', () => {
  it('keeps the built-in texts when the package gives none ({})', () => {
    expect(parseTexts({}, 'ru')).toEqual(BUILT_IN.ru)
  })

  it("takes the package's texts of the language over its built-in ones", () => {
    expect(parseTexts({ ru: { title: 'Праймер', unknown: 'x' } }, 'ru')).toEqual({
      ...BUILT_IN.ru,
      title: 'Праймер',
    })
  })

  it('takes a text only another part gives as built-in, not as that part has it', () => {
    const raw = { en: { title: 'Garden Party', retry: 'Again' }, ru: { title: 'Праймер' } }
    expect(parseTexts(raw, 'ru')).toEqual({ ...BUILT_IN.ru, title: 'Праймер' })
  })

  it('takes the built-in texts of a language the package does not have', () => {
    expect(parseTexts({ en: { title: 'Garden Party' } }, 'ru')).toEqual(BUILT_IN.ru)
  })

  it.each([
    ['not an object', null],
    ['an array', []],
    ['a language not an object', { ru: 'x' }],
    ['a text not a string', { ru: { retry: 1 } }],
  ])('refuses %s', (_name, raw) => {
    expect(() => parseTexts(raw, 'ru')).toThrow(TextsError)
  })

  it('refuses a language the page does not have', () => {
    expect(() => parseTexts({}, 'de')).toThrow('de is not a language of the page')
    expect(() => parseTexts({ en: {} }, 'en')).toThrow('en is not a language of the page')
  })
})

describe('loadTexts', () => {
  it(`reads ${TEXTS_PATH} without the cache`, async () => {
    const fetchFn = answer(200, '{"ru":{"retry":"Снова"}}')
    expect((await loadTexts('ru', fetchFn)).retry).toBe('Снова')
    expect(fetchFn).toHaveBeenCalledWith(TEXTS_PATH, { cache: 'no-store' })
  })

  it('refuses an answer that is not 200 or not JSON', async () => {
    await expect(loadTexts('ru', answer(500, 'invalid'))).rejects.toThrow('answered 500')
    await expect(loadTexts('ru', answer(200, '<html>'))).rejects.toThrow('is not JSON')
  })
})

describe('textsOrBuiltIn', () => {
  it("gives the package's texts when it is read", async () => {
    const report = vi.fn()
    const texts = await textsOrBuiltIn('ru', report, answer(200, '{"ru":{"title":"Праймер"}}'))
    expect(texts).toEqual({ ...BUILT_IN.ru, title: 'Праймер' })
    expect(report).not.toHaveBeenCalled()
  })

  it.each([
    ['not JSON', answer(200, '{'), 'is not JSON'],
    ['refused by the container', answer(500, 'invalid'), 'answered 500'],
    ['not texts', answer(200, '{"ru":{"title":1}}'), 'ru.title is not a string'],
    [
      'no answer at all',
      vi.fn(async () => {
        throw new TypeError('Failed to fetch')
      }) as unknown as typeof fetch,
      'Failed to fetch',
    ],
  ])('gives the built-in texts of the language for an answer %s', async (_name, fetchFn, why) => {
    const report = vi.fn()
    expect(await textsOrBuiltIn('ru', report, fetchFn)).toEqual(BUILT_IN.ru)
    expect(report).toHaveBeenCalledOnce()
    expect(report.mock.calls[0]?.[0]).toContain(why)
  })
})
