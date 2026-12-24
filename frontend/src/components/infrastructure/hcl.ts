/** Colors for code that comes from the API: enough for HCL, and no highlighter in the browser. */
export type Token = { text: string; color?: string }

const PARTS =
  /(#.*$)|("(?:\\.|[^"\\])*")|\b(true|false|null|\d+(?:\.\d+)?)\b|^(\s*)(terraform|locals|provider|module|resource|variable|output|moved|backend|required_providers|default_tags)\b/g

export function tokensOf(line: string): Token[] {
  const found: Token[] = []
  let end = 0
  for (const match of line.matchAll(PARTS)) {
    if (match.index > end) found.push({ text: line.slice(end, match.index) })
    const [all, comment, string, constant, space, keyword] = match
    if (keyword) found.push({ text: space ?? '' }, { text: keyword, color: 'var(--shiki-token-keyword)' })
    else
      found.push({
        text: all,
        color: `var(--shiki-token-${comment ? 'comment' : string ? 'string' : constant ? 'constant' : 'parameter'})`
      })
    end = match.index + all.length
  }
  if (end < line.length) found.push({ text: line.slice(end) })
  return found.filter((token) => token.text)
}

/** The files somebody reads first, and behind them the blocks that are the same for everybody. */
export function folderOf<T extends { path: string; shared: boolean }>(files: T[]): { own: T[]; blocks: [string, T[]][] } {
  const blocks = new Map<string, T[]>()
  for (const file of files) {
    if (!file.shared) continue
    const name = file.path.split('/')[1] ?? ''
    blocks.set(name, [...(blocks.get(name) ?? []), file])
  }
  return { own: files.filter((file) => !file.shared), blocks: [...blocks] }
}
