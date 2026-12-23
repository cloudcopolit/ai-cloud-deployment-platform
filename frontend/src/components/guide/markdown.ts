/**
 * The little Markdown the guide and the legal texts use, as data. No HTML passes through: everything is rendered as
 * text by React.
 */
export type Inline =
  | { kind: 'text' | 'strong' | 'code'; text: string }
  | { kind: 'link'; text: string; href: string }

export type Block =
  | { kind: 'paragraph'; inlines: Inline[] }
  | { kind: 'list'; ordered: boolean; items: Inline[][] }
  | { kind: 'code'; text: string }

const INLINE = /\*\*([^*]+)\*\*|`([^`]+)`|\[([^\]]+)\]\((?:([a-z0-9-]+)\.md(#[a-z0-9-]+)?|(\/[a-z0-9-][a-z0-9/-]*))\)/g

export function parseInline(text: string): Inline[] {
  const out: Inline[] = []
  let at = 0
  for (const match of text.matchAll(INLINE)) {
    if (match.index > at) out.push({ kind: 'text', text: text.slice(at, match.index) })
    const [whole, strong, code, label, page, anchor = '', path] = match
    if (strong) out.push({ kind: 'strong', text: strong })
    else if (code) out.push({ kind: 'code', text: code })
    else out.push({ kind: 'link', text: label, href: path ?? `/guide/${page}${anchor}` })
    at = match.index + whole.length
  }
  if (at < text.length) out.push({ kind: 'text', text: text.slice(at) })
  return out
}

const BULLET = /^- /
const NUMBER = /^\d+\. /

export function parseMarkdown(source: string): Block[] {
  const blocks: Block[] = []
  const parts = source.split(/(^```\n[\s\S]*?^```$)/m)
  for (const part of parts) {
    if (part.startsWith('```')) {
      blocks.push({ kind: 'code', text: part.slice(4, -4) })
      continue
    }
    for (const chunk of part.split(/\n{2,}/).map((text) => text.trim()).filter(Boolean)) {
      const lines = chunk.split('\n')
      const marker = BULLET.test(lines[0]) ? BULLET : NUMBER.test(lines[0]) ? NUMBER : null
      if (marker) {
        const items = lines.map((line) => parseInline(line.replace(marker, '')))
        blocks.push({ kind: 'list', ordered: marker === NUMBER, items })
      } else {
        blocks.push({ kind: 'paragraph', inlines: parseInline(lines.join(' ')) })
      }
    }
  }
  return blocks
}
