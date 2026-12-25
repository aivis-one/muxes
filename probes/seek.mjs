// Where Chrome really is in a file after a seek (probes/test_grid.py): a line of JSON
//   { <file>: [[asked, frame, samples, [[currentTime, clock], ...]], ...] }
// for every file of the directory. The sound is taken as the show plays it, out of an
// <audio> into an AudioContext, with the frame of the clock it came at.

import { readFileSync } from 'node:fs'
import { createServer } from 'node:http'
import { createRequire } from 'node:module'
import { join } from 'node:path'

const [directory, frontend, seconds, ...names] = process.argv.slice(2)
const { chromium } = createRequire(join(frontend, 'package.json'))('playwright-core')
const server = createServer((request, response) => {
  const name = request.url.slice(1)
  if (!names.includes(name)) return response.setHeader('Content-Type', 'text/html').end('<body>')
  response.setHeader('Content-Type', name.endsWith('.mp4') ? 'audio/mp4' : 'audio/mpeg')
  response.end(readFileSync(join(directory, name)))
}).listen(0, '127.0.0.1')
await new Promise((ready) => server.once('listening', ready))

async function heard([name, places]) {
  const context = new AudioContext({ sampleRate: 44100 })
  const code = `registerProcessor('tap', class extends AudioWorkletProcessor {
    process([[left]]) { this.port.postMessage([currentFrame, left ? left.slice() : new Float32Array(128)]); return true }
  })`
  await context.audioWorklet.addModule(URL.createObjectURL(new Blob([code], { type: 'text/javascript' })))
  const audio = new Audio(URL.createObjectURL(await (await fetch(`/${name}`)).blob())) // as the screen has it
  const tap = new AudioWorkletNode(context, 'tap')
  context.createMediaElementSource(audio).connect(tap)
  tap.connect(context.destination)
  await context.resume()
  const wait = (ms) => new Promise((done) => setTimeout(done, ms))
  const found = []
  for (const place of places) {
    let blocks = []
    tap.port.onmessage = ({ data }) => blocks.push(data)
    const there = new Promise((done) => (audio.onseeked = done))
    audio.currentTime = place
    await there
    await audio.play()
    await wait(700)
    blocks = []
    const clocks = []
    for (let i = 0; i < 25; i++) {
      clocks.push([audio.currentTime, context.currentTime])
      await wait(17)
    }
    await wait(120)
    audio.pause()
    const samples = blocks.flatMap(([, block]) => Array.from(block, (v) => Math.round(v * 1e5) / 1e5))
    found.push([place, blocks[0][0], samples.slice(0, 20480), clocks])
  }
  await context.close()
  return found
}

const chrome = await chromium.launch({
  executablePath: process.env.SCREEN_CHROME ?? '/usr/bin/google-chrome',
  args: ['--no-proxy-server', '--autoplay-policy=no-user-gesture-required'],
})
const page = await chrome.newPage()
await page.goto(`http://127.0.0.1:${server.address().port}/`)
const all = {}
for (const name of names) all[name] = await page.evaluate(heard, [name, seconds.split(',').map(Number)])
console.log(JSON.stringify(all))
await chrome.close()
server.close()
