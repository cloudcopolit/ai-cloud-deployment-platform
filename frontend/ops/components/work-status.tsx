import { StatusBadge } from '@/components/app/status-badge'
import { DEPLOYMENT_STATUS, type Tone } from '@/lib/deployments/status'
import type { Schemas } from '~/lib/api'
import { words } from '~/lib/text'

const TONE: Record<Schemas['WorkRow']['state'], Tone> = { waiting: 'muted', running: 'info', failed: 'bad', done: 'ok' }

export function WorkStatus({ work }: { work: Schemas['WorkRow'] }) {
  return (
    <span className="flex flex-wrap items-center gap-1.5">
      <StatusBadge
        tone={DEPLOYMENT_STATUS[work.status]?.tone ?? TONE[work.state]}
        label={words(work.status)}
        moving={work.state === 'running' && !work.stuck}
      />
      {work.stuck ? <StatusBadge tone="warn" label="No sign of life" /> : null}
    </span>
  )
}
