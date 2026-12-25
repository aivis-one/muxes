// A build of the screen with something changed in it: a defect that a probe must see.

import { mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { build } from 'vite'

export type Edit = [file: string, from: string, to: string]

// Gives the directory of the build to `use`, and takes it away after.
export async function planted(edits: Edit[], use: (dist: string) => Promise<void>): Promise<void> {
  const dist = mkdtempSync(join(tmpdir(), 'screen-'))
  const laid = new Set<Edit>()
  try {
    await build({
      logLevel: 'error',
      build: { outDir: dist, emptyOutDir: true },
      plugins: [
        {
          name: 'planted',
          enforce: 'pre',
          transform(code, id) {
            for (const edit of edits) {
              const [file, from, to] = edit
              if (!id.endsWith(file)) continue
              if (code.split(from).length !== 2) throw new Error(`not once in ${file}: ${from}`)
              laid.add(edit)
              code = code.replace(from, to)
            }
            return code
          },
        },
      ],
    })
    if (laid.size !== edits.length) throw new Error('an edit was not laid')
    await use(dist)
  } finally {
    rmSync(dist, { recursive: true })
  }
}
