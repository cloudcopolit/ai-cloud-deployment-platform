import { Loader2, Search, X } from 'lucide-react'

import { Input } from '@/components/ui/input'
import { cn } from '@/lib/utils'

/**
 * One look for two different things, told apart by their words: "Filter …" narrows what is on the
 * page and answers at once; "Search …" asks the server and can take time or fail.
 */
export function SearchField({
  kind,
  noun,
  value,
  onChange,
  status,
  busy = false,
  className
}: {
  kind: 'filter' | 'search'
  /** in the plural: "environments" */
  noun: string
  value: string
  onChange: (value: string) => void
  /** what it found, in words; read out when it changes */
  status?: string
  busy?: boolean
  className?: string
}) {
  const label = `${kind === 'filter' ? 'Filter' : 'Search'} ${noun}`
  const Icon = busy ? Loader2 : Search
  return (
    <div className={cn('flex items-center gap-3', className)}>
      <div className="relative w-full max-w-xs">
        <Icon
          className={cn('pointer-events-none absolute start-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground', busy && 'animate-spin')}
          aria-hidden
        />
        <Input
          type="search"
          aria-label={label}
          placeholder={label}
          value={value}
          onChange={(event) => onChange(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'Escape') onChange('')
          }}
          className="ps-8 pe-8 [&::-webkit-search-cancel-button]:hidden"
        />
        {value ? (
          <button
            type="button"
            aria-label="Clear"
            onClick={() => onChange('')}
            className="absolute end-1 top-1/2 grid size-7 -translate-y-1/2 place-items-center rounded-md text-muted-foreground hover:text-foreground"
          >
            <X className="size-4" aria-hidden />
          </button>
        ) : null}
      </div>
      <span role="status" className="text-xs whitespace-nowrap text-muted-foreground">
        {status}
      </span>
    </div>
  )
}
