import { Badge } from '@/components/ui/badge'
import type { Schemas } from '~/lib/api'
import { words } from '~/lib/text'

const TONE = { waiting: 'outline', running: 'info', failed: 'destructive', done: 'secondary' } as const

export function WorkStatus({ work }: { work: Schemas['WorkRow'] }) {
  return (
    <span className="flex flex-wrap items-center gap-1.5">
      <Badge variant={TONE[work.state]}>{words(work.status)}</Badge>
      {work.stuck ? <Badge variant="warning">No sign of life</Badge> : null}
    </span>
  )
}
