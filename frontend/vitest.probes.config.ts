import { defineConfig } from 'vitest/config'

// The probes of the screen, in Chrome, on the built files: `npm run build` first. One file at
// a time: a picture that is drawn with no graphics card takes the whole machine, and the
// sound that is measured beside it has gaps.
export default defineConfig({
  test: {
    environment: 'node',
    include: ['probes/**/*.probe.ts'],
    testTimeout: 400_000,
    hookTimeout: 150_000,
    expect: { poll: { timeout: 20_000 } }, // by default a second: a slow machine needs more
    fileParallelism: false,
  },
})
