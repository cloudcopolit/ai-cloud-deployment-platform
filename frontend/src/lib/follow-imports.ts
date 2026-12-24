import { existsSync, readFileSync } from 'node:fs'
import { join } from 'node:path'

/** For tests: every file of ours that these files bring with them. `later` also follows what is
 *  fetched on demand. */
export function followImports(files: string[], { later = false } = {}): Set<string> {
  const seen = new Set<string>()
  const read = (file: string): void => {
    if (seen.has(file)) return
    seen.add(file)
    const source = readFileSync(file, 'utf8').replaceAll(/^import type .*$/gm, '')
    for (const [, from] of source.matchAll(later ? /(?:from|import\()\s*'([^']+)'/g : /from\s*'([^']+)'/g)) {
      const base = from.startsWith('@/') ? join('src', from.slice(2)) : from.startsWith('.') ? join(file, '..', from) : null
      const found = base && [`${base}.tsx`, `${base}.ts`, `${base}/index.ts`].find((path) => existsSync(path))
      if (found) read(found)
    }
  }
  files.forEach(read)
  return seen
}
