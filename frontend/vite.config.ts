import { readFileSync } from 'node:fs'
import { defineConfig, type Plugin } from 'vite'
import vue from '@vitejs/plugin-vue'

// The code of other people goes to every guest's browser, and its licenses with it: one
// text beside the page, `/licenses.txt`, put together from the files that lie by the code.
const LICENSES = [
  'src/screen/CREDITS.txt',
  'src/screen/show/audio/LICENSE.auto-dj-ai.txt',
  'src/screen/show/fly/LICENSE.fly67.txt',
  'node_modules/three/LICENSE',
  'node_modules/fireworks-js/LICENSE',
  'src/screen/show/skins/LICENSE.christmas-scene.txt',
  'src/screen/show/vendor/LICENSE.qrcode.txt',
  'src/screen/show/fly/parts.NOTICE.txt',
  'src/screen/show/fly/parts.LICENSE.txt',
]

function licenses(): Plugin {
  return {
    name: 'licenses',
    generateBundle() {
      const read = (path: string): string =>
        `${path.split('/').pop()} -- ${path}\n\n${readFileSync(path, 'utf-8').trim()}\n`
      const source = LICENSES.map(read).join(`\n${'='.repeat(80)}\n\n`)
      this.emitFile({ type: 'asset', fileName: 'licenses.txt', source })
    },
  }
}

// No instance value enters the build: the API origin is read from
// /config.json when the page starts (src/config.ts), and the container
// renders that file from its environment when it starts.
//
// Two entries: the page, and the screen of a party (src/screen/screen.ts), which the page
// loads at the address `/screen` alone (src/main.ts). As an entry it is one file, and the
// probes play the very file the image carries (probes/). Its export must outlive the build,
// hence the signatures.
export default defineConfig({
  plugins: [vue(), licenses()],
  build: {
    target: 'es2022',
    sourcemap: false,
    assetsInlineLimit: 0, // `data:` is no address of ours: the policy of the page refuses it
    chunkSizeWarningLimit: 800, // kB: three.js, in the piece of the screen alone
    rollupOptions: {
      input: { index: 'index.html', screen: 'src/screen/screen.ts' },
      preserveEntrySignatures: 'exports-only',
    },
  },
})
