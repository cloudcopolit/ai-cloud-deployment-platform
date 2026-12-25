'use client'

import Link from '@/components/app/link'

import { DataTable } from '@/components/app/data-table'
import { JobBadge } from '@/components/app/status-badge'
import { Time } from '@/components/app/time'
import type { AnalysisJob } from '@/lib/api/schemas'
import { shortSha } from '@/lib/format'

export function AnalysesTable({ analyses, base }: { analyses: AnalysisJob[]; base: string }) {
  return (
    <DataTable
      caption="Analyses of this repository"
      rows={analyses}
      rowKey={(a) => a.id}
      empty={<p className="text-sm text-muted-foreground">None yet.</p>}
      columns={[
        {
          id: 'commit',
          header: 'Commit',
          lead: true,
          cell: (a) => (
            <Link
              href={`${base}/analyses/${a.id}`}
              className="inline-flex min-h-6 items-center font-mono text-[0.8125rem] font-medium underline-offset-4 hover:underline"
            >
              {shortSha(a.commit_sha)}
            </Link>
          )
        },
        {
          id: 'branch',
          header: 'Branch',
          cell: (a) => <span className="font-mono text-[0.8125rem] break-all">{a.branch_name ?? '—'}</span>
        },
        { id: 'found', header: 'Found', cell: (a) => `${a.services_count} ${a.services_count === 1 ? 'service' : 'services'}` },
        { id: 'state', header: 'State', cell: (a) => <JobBadge status={a.status} compact /> },
        { id: 'when', header: 'When', cell: (a) => <Time at={a.created_at} show="both" /> }
      ]}
    />
  )
}
