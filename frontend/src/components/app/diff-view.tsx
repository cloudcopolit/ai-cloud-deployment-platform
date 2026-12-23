import { diffLines, hunks } from '@/lib/diff'
import { cn } from '@/lib/utils'

const LOOK = {
  same: { mark: ' ', word: '', className: '' },
  added: { mark: '+', word: 'added: ', className: 'bg-info/10' },
  removed: { mark: '−', word: 'removed: ', className: 'bg-muted line-through decoration-muted-foreground/60' }
} as const

/** What changed between two versions of a file, for reading. Values of secrets never get here. */
export function DiffView({ before, after, title }: { before: string; after: string; title: string }) {
  const parts = hunks(diffLines(before, after))
  const lines = parts.flatMap((part) => part.lines)
  const count = (kind: 'added' | 'removed') => lines.filter((line) => line.kind === kind).length
  return (
    <figure className="overflow-hidden rounded-xl border">
      <figcaption className="flex flex-wrap items-center justify-between gap-2 border-b bg-muted px-3.5 py-2 text-xs text-muted-foreground">
        <span className="font-mono">{title}</span>
        <span>
          {count('added')} lines added, {count('removed')} removed
        </span>
      </figcaption>
      {parts.length === 0 ? <p className="p-3.5 text-sm text-muted-foreground">Both versions are the same.</p> : null}
      <div tabIndex={0} role="group" dir="ltr" aria-label={`Changes in ${title}`} className="overflow-x-auto font-mono text-[0.8125rem] leading-5">
        <div className="min-w-max py-1.5">
          {parts.map((part, i) => (
            <div key={i}>
              {part.skipped ? (
                <p className="bg-muted/60 px-3.5 py-0.5 text-xs text-muted-foreground">{part.skipped} equal lines</p>
              ) : null}
              {part.lines.map((line, j) => {
                const look = LOOK[line.kind]
                return (
                  <div key={j} className={cn('flex pe-4', look.className)}>
                    <span aria-hidden className="w-10 shrink-0 pe-2 text-end text-muted-foreground no-underline select-none">
                      {line.before ?? ''}
                    </span>
                    <span aria-hidden className="w-9 shrink-0 pe-2 text-end text-muted-foreground no-underline select-none">
                      {line.after ?? ''}
                    </span>
                    <span aria-hidden className="w-4 shrink-0 font-semibold select-none">
                      {look.mark}
                    </span>
                    <span className="whitespace-pre">
                      {look.word ? <span className="sr-only">{look.word}</span> : null}
                      {line.text || ' '}
                    </span>
                  </div>
                )
              })}
            </div>
          ))}
        </div>
      </div>
    </figure>
  )
}
