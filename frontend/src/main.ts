import { createApp } from 'vue'
import { createWebHistory } from 'vue-router'
import './theme.css'
import './controls.css'
import App from './App.vue'
import { arrive } from './arrive'
import { loadConfig, type RuntimeConfig } from './config'
import { createPageRouter } from './router'
import { LANGUAGES, FALLBACK_LANGUAGE, chooseLanguage, loadTexts, type Texts } from './texts'
import { sayUnread, waitOf } from './unread'

interface Read {
  config: RuntimeConfig | null
  texts: Texts | null
  language: string
}

// The instance's languages are known once /config.json is read; when it cannot
// be read the page speaks the first of the browser's languages the product
// has, else FALLBACK_LANGUAGE. What went wrong is for the console, the page has a
// sentence for the person (App.vue; with no texts at all, ./unread.ts).
async function read(): Promise<Read> {
  const preferred = navigator.languages ?? [navigator.language]
  let config: RuntimeConfig | null = null
  let texts: Texts | null = null
  let language = chooseLanguage(preferred, LANGUAGES, FALLBACK_LANGUAGE)
  try {
    config = await loadConfig()
    language = chooseLanguage(preferred, config.languages, config.defaultLanguage)
  } catch (error: unknown) {
    console.error(`the page is not configured: ${String(error)}`)
  }
  try {
    texts = await loadTexts(language)
  } catch (error: unknown) {
    console.error(`the texts of the brand are not read: ${String(error)}`)
  }
  return { config, texts, language }
}

// One try at a time, and both files in each: what kept the one from being read, a network
// that is down, most often kept the other. The screen of a party waits for the
// configuration too: nobody stands by it to load the page again.
async function start(): Promise<void> {
  const place = document.getElementById('app') as HTMLElement
  const isScreen = /^\/screen(\/|$)/.test(window.location.pathname)
  let { config, texts, language } = await read()
  document.documentElement.lang = language
  for (let tries = 0; texts === null || (isScreen && config === null); tries += 1) {
    if (tries === 0) sayUnread(place, language)
    await new Promise((done) => setTimeout(done, waitOf(tries)))
    ;({ config, texts, language } = await read())
    document.documentElement.lang = language
  }
  document.title = texts.title
  // The screen of a party is no part of the cabinet: it comes by itself, with its own way in.
  if (isScreen && config !== null) {
    const { openScreen } = await arrive(
      () => import('./screen/page'),
      () => sayUnread(place, language),
    )
    await openScreen(place, config.apiOrigin, texts, language)
    return
  }
  const app = createApp(App, { config, texts })
  const router = createPageRouter(createWebHistory())
  app.use(router)
  await router.isReady() // the page begins at its address, not at `/`
  app.mount('#app')
}

void start()
