import Link from 'next/link'

import type { Say } from '@/lib/text/say'
import { useText } from '#text'
import { parseMarkdown, type Inline } from './markdown'

function Words({ inlines, t }: { inlines: Inline[]; t: Say }) {
  return inlines.map((inline, index) => {
    if (inline.kind === 'strong')
      return (
        <strong key={index}>
          <bdi>{inline.text}</bdi>
        </strong>
      )
    if (inline.kind === 'code')
      return (
        <code key={index} dir="ltr" className="rounded bg-muted px-1 py-0.5 font-mono text-[0.85em] break-words">
          {inline.text}
        </code>
      )
    if (inline.kind === 'link')
      return (
        <Link key={index} href={t.to(inline.href)} className="text-primary underline underline-offset-4">
          {inline.text}
        </Link>
      )
    return inline.text
  })
}

export function Prose({ text }: { text: string }) {
  const t = useText()
  return (
    <div className="space-y-3 leading-relaxed">
      {parseMarkdown(text).map((block, index) => {
        if (block.kind === 'code')
          return (
            <pre key={index} dir="ltr" tabIndex={0} className="overflow-x-auto rounded-xl border bg-muted p-3 font-mono text-sm">
              {block.text}
            </pre>
          )
        if (block.kind === 'paragraph')
          return (
            <p key={index}>
              <Words inlines={block.inlines} t={t} />
            </p>
          )
        const List = block.ordered ? 'ol' : 'ul'
        return (
          <List key={index} className={`space-y-1.5 ps-5 ${block.ordered ? 'list-decimal' : 'list-disc'}`}>
            {block.items.map((item, place) => (
              <li key={place}>
                <Words inlines={item} t={t} />
              </li>
            ))}
          </List>
        )
      })}
    </div>
  )
}
