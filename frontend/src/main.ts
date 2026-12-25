import { createApp } from 'vue'
import { createWebHistory } from 'vue-router'
import './theme.css'
import './controls.css'
import App from './App.vue'
import { loadConfig, type RuntimeConfig } from './config'
import { createPageRouter } from './router'
import { BUILT_IN, FALLBACK_LANGUAGE, chooseLanguage, textsOrBuiltIn } from './texts'

// The instance's languages are known once /config.json is read; when it cannot
// be read the page speaks the first of the browser's languages the product
// has, else FALLBACK_LANGUAGE. The texts of the brand do not depend on it: the
// page and its tab have the brand's name either way. What went wrong is for
// the console, the page has a sentence for the person (App.vue).
async function start(): Promise<void> {
  const preferred = navigator.languages ?? [navigator.language]
  let config: RuntimeConfig | null = null
  let language = chooseLanguage(preferred, Object.keys(BUILT_IN), FALLBACK_LANGUAGE)
  try {
    config = await loadConfig()
    language = chooseLanguage(preferred, config.languages, config.defaultLanguage)
  } catch (error: unknown) {
    console.error(`the page is not configured: ${String(error)}`)
  }
  document.documentElement.lang = language
  const texts = await textsOrBuiltIn(language)
  document.title = texts.title
  // The screen of a party is no part of the cabinet: it comes by itself, with its own way in.
  if (config !== null && /^\/screen(\/|$)/.test(window.location.pathname)) {
    const { openScreen } = await import('./screen/page')
    await openScreen(document.getElementById('app') as HTMLElement, config.apiOrigin, texts)
    return
  }
  const app = createApp(App, { config, texts })
  const router = createPageRouter(createWebHistory())
  app.use(router)
  await router.isReady() // the page begins at its address, not at `/`
  app.mount('#app')
}

void start()
