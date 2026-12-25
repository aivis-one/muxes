import { readFileSync } from 'node:fs'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { createMemoryHistory } from 'vue-router'
import App from './App.vue'
import HomePage from './HomePage.vue'
import source from './App.vue?raw'
import home from './HomePage.vue?raw'
import form from './PartyForm.vue?raw'
import list from './PartyList.vue?raw'
import tracks from './PartyMusic.vue?raw'
import party from './PartyPage.vue?raw'
import page from '../index.html?raw'
import { createPageRouter } from './router'
import { BUILT_IN, type Texts } from './texts'

const CONFIG = { apiOrigin: 'https://api.example.com', languages: ['ru'], defaultLanguage: 'ru' }

beforeEach(() => {
  vi.stubGlobal(
    'fetch',
    vi.fn(() => new Promise(() => {})),
  )
})
afterEach(() => {
  vi.unstubAllGlobals()
})

// A color, or a picture, written out.
const LITERAL = /#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(|url\(/

describe('App', () => {
  it('says it is not configured, and asks nobody anything', () => {
    const wrapper = mount(App, { props: { config: null } })
    expect(wrapper.get('[data-test="config-error"]').text()).toBe(BUILT_IN.ru?.config_error)
    expect(wrapper.get('[data-test="config-error"]').attributes('role')).toBe('alert')
    expect(wrapper.findComponent(HomePage).exists()).toBe(false)
    expect(fetch).not.toHaveBeenCalled()
  })

  it('gives its one page the address of the API and the texts it is given', () => {
    const texts = { ...(BUILT_IN.ru as Texts), title: 'Garden Party', loading: 'Wait.' }
    const plugins = [createPageRouter(createMemoryHistory())]
    const given = mount(App, { props: { config: CONFIG, texts }, global: { plugins } })
    expect(given.get('[data-test="title"]').text()).toBe('Garden Party')
    expect(given.get('[data-test="loading"]').text()).toBe('Wait.')
    expect(given.find('[data-test="config-error"]').exists()).toBe(false)
    expect(given.getComponent(HomePage).props('apiOrigin')).toBe('https://api.example.com')
    const builtIn = mount(App, { props: { config: null } })
    expect(builtIn.get('[data-test="title"]').text()).toBe(BUILT_IN.ru?.title)
  })

  it('has the built-in title in the tab until the texts are known', () => {
    expect(page).toContain(`<title>${BUILT_IN.ru?.title}</title>`)
    expect(page).toContain('<html lang="ru">')
  })

  it('takes colors, fonts and the logo only from custom properties', () => {
    for (const each of [source, home, form, list, tracks, party]) {
      const style = each.slice(each.indexOf('<style'))
      expect(style.length).toBeGreaterThan(50)
      expect(style).not.toMatch(LITERAL)
    }
    const controls = readFileSync('src/controls.css', 'utf-8') // vitest runs in frontend/
    expect(controls).toContain('var(--color-brand-primary)')
    expect(controls).not.toMatch(LITERAL)
  })

  it('hides what is hidden, though a field has a display of its own', () => {
    const controls = readFileSync('src/controls.css', 'utf-8')
    expect(controls).toMatch(/^\[hidden\] \{\n {2}display: none;\n\}$/m)
  })
})
