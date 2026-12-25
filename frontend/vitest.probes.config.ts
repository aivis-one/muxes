import { defineConfig } from 'vitest/config'

// The probes of the screen, in Chrome, on the built files: `npm run build` first. Three files
// at a time: those of the sound mostly wait, those of the picture take the machine whole.
export default defineConfig({
  test: {
    environment: 'node',
    include: ['probes/**/*.probe.ts'],
    testTimeout: 200_000,
    hookTimeout: 60_000,
    maxWorkers: 3,
  },
})
