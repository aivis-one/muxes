// Chrome for the probes of the server (probes/laptop.py), which are of Python: a command a
// line in, an answer a line out, both JSON.
//
// The three domains lead to the nginx in front, whose certificate is the run's own. There is
// no WebGL unless a laptop asks for its `picture`: without a graphics card that takes the
// whole machine, so its window is a small one.

import { createInterface } from 'node:readline'
import { chromium } from 'playwright-core'

const [port, ...domains] = process.argv.slice(2)
const chrome = await chromium.launch({
  executablePath: process.env.SCREEN_CHROME ?? '/usr/bin/google-chrome',
  args: [
    '--no-proxy-server', // everything is on this machine
    ...['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'],
    `--host-resolver-rules=${domains.map((name) => `MAP ${name} 127.0.0.1:${port}`).join(',')}`,
  ],
})
const laptops = new Map() // name -> { context, page, said }
// What broke the policy of the page (nginx/default.conf.template), of every page there was.
const broken = []

function noPicture() {
  const { getContext } = HTMLCanvasElement.prototype
  HTMLCanvasElement.prototype.getContext = function (kind, ...more) {
    return kind.startsWith('webgl') ? null : getContext.call(this, kind, ...more)
  }
}

function watch(laptop, page) {
  laptop.page = page
  page.on('console', (message) => {
    laptop.said.push(message.text())
    if (message.text().includes('Content Security Policy')) {
      broken.push(`${page.url()}: ${message.text()}`)
    }
  })
  page.on('pageerror', (error) => laptop.said.push(`uncaught: ${error.message}`))
}

let counting = null

const COMMANDS = {
  async open({ name, cookies, picture }) {
    const viewport = picture ? { width: 320, height: 180 } : { width: 1280, height: 720 }
    const context = await chrome.newContext({ ignoreHTTPSErrors: true, viewport })
    if (!picture) await context.addInitScript(noPicture)
    await context.addCookies(cookies)
    const laptop = { context, picture, said: [] }
    watch(laptop, await context.newPage())
    laptops.set(name, laptop)
  },
  go: ({ name, url }) =>
    laptops
      .get(name)
      .page.goto(url)
      .then(() => null),
  address: ({ name }) => laptops.get(name).page.url(),
  reload: ({ name }) =>
    laptops
      .get(name)
      .page.reload()
      .then(() => null),
  async press({ name, selector, tab }) {
    const laptop = laptops.get(name)
    const opened = tab ? laptop.context.waitForEvent('page') : null
    // Before a click Playwright waits for two frames in a row with the button in one place. A
    // laptop that draws has a frame in some seconds, or in none while the shaders of a look are
    // made, and the wait ran out (seen in CI). There the mouse is pressed at once: by the same
    // events, so it is a press of a person to the page; and a button that something covers does
    // not get it.
    const how = laptop.picture ? { force: true, timeout: 120_000 } : { timeout: 20_000 }
    await laptop.page.click(selector, how)
    if (opened) watch(laptop, await opened)
  },
  text: ({ name, selector }) =>
    laptops
      .get(name)
      .page.locator(selector)
      .first()
      .textContent({ timeout: 100 })
      .catch(() => null),
  sees: ({ name, selector }) => laptops.get(name).page.locator(selector).first().isVisible(),
  // The mean colour of what is seen: red, green and blue, 0..255. Every point is counted here:
  // a picture drawn into one point may be, by the Chrome, the mean of it or its very middle.
  // They are counted on a page of nobody: the policy of ours lets in no `data:`.
  async colour({ name }) {
    const { page } = laptops.get(name)
    const shot = (await page.screenshot({ timeout: 60_000 })).toString('base64')
    counting ??= await chrome.newPage()
    return counting.evaluate(async (shot) => {
      const image = new Image()
      image.src = `data:image/png;base64,${shot}`
      await image.decode()
      const { width, height } = image
      const canvas = Object.assign(document.createElement('canvas'), { width, height })
      const context = canvas.getContext('2d')
      context.drawImage(image, 0, 0)
      const { data } = context.getImageData(0, 0, width, height)
      const sums = [0, 0, 0]
      for (let at = 0; at < data.length; at += 4) {
        for (const each of [0, 1, 2]) sums[each] += data[at + each]
      }
      return sums.map((sum) => Math.round(sum / (width * height)))
    }, shot)
  },
  run: ({ name, code }) => laptops.get(name).page.evaluate(code),
  // Files a person chooses, though the field itself is hidden behind its button.
  choose: ({ name, selector, files }) =>
    laptops
      .get(name)
      .page.setInputFiles(selector, files)
      .then(() => null),
  // The page of ours in a frame of the page at `from`: whether anything of it is there.
  async framed({ name, from, url }) {
    const { page } = laptops.get(name)
    await page.goto(from)
    await page.evaluate((url) => {
      document.body.append(Object.assign(document.createElement('iframe'), { src: url }))
    }, url)
    const frame = await (await page.waitForSelector('iframe')).contentFrame()
    await frame.waitForURL((at) => at.protocol !== 'about:')
    return frame.evaluate(() => document.querySelector('#app') !== null)
  },
  // All that broke it since the last time, and it is forgotten.
  broken: () => broken.splice(0),
  offline: ({ name, yes }) => laptops.get(name).context.setOffline(yes),
  said: ({ name }) => laptops.get(name).said,
  close: ({ name }) => laptops.get(name).context.close(),
}

for await (const line of createInterface({ input: process.stdin })) {
  const command = JSON.parse(line)
  let answer
  try {
    answer = { value: (await COMMANDS[command.do](command)) ?? null }
  } catch (error) {
    answer = { error: String(error) }
  }
  process.stdout.write(`${JSON.stringify(answer)}\n`)
}
await chrome.close()
