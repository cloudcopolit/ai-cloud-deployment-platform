import Link from 'next/link'

import { PageHeader } from '@/components/app/page-header'
import { ErrorState } from '@/components/app/states'
import { WorkTable } from '~/components/work-table'
import { get, type Schemas } from '~/lib/api'

export const metadata = { title: 'Work' }

const STATES = [
  ['failed', 'Failed'],
  ['running', 'Running'],
  ['waiting', 'Waiting'],
  ['done', 'Done'],
  ['all', 'All']
] as const
const KINDS = [
  ['all', 'Everything'],
  ['analysis', 'Analyses'],
  ['deployment', 'Deployments'],
  ['delivery', 'Deliveries']
] as const

export default async function WorkPage({ searchParams }: { searchParams: Promise<{ state?: string; kind?: string }> }) {
  const asked = await searchParams
  const state = STATES.find(([key]) => key === asked.state)?.[0] ?? 'failed'
  const kind = KINDS.find(([key]) => key === asked.kind)?.[0] ?? 'all'
  const query = new URLSearchParams()
  if (state !== 'all') query.set('state', state)
  if (kind !== 'all') query.set('kind', kind)
  const found = await get<Schemas['WorkRow'][]>(`/work?${query}`)
  return (
    <>
      <PageHeader title="Work" description="Analyses, deployments and deliveries of all customers, newest first." />
      <div className="flex flex-wrap gap-x-8 gap-y-3">
        <Choice name="State" options={STATES} chosen={state} href={(key) => `/work?state=${key}&kind=${kind}`} />
        <Choice name="Kind" options={KINDS} chosen={kind} href={(key) => `/work?state=${state}&kind=${key}`} />
      </div>
      {found.ok ? (
        <WorkTable rows={found.data} label="Work" empty="Nothing fits." />
      ) : (
        <ErrorState failure={found} />
      )}
    </>
  )
}

function Choice({
  name,
  options,
  chosen,
  href
}: {
  name: string
  options: readonly (readonly [string, string])[]
  chosen: string
  href: (key: string) => string
}) {
  return (
    <nav aria-label={name} className="flex flex-wrap rounded-lg border p-0.5 text-sm">
      {options.map(([key, label]) => (
        <Link
          key={key}
          href={href(key)}
          aria-current={key === chosen ? 'true' : undefined}
          className={`rounded-md px-3 py-1 ${key === chosen ? 'bg-muted font-medium' : 'text-muted-foreground hover:text-foreground'}`}
        >
          {label}
        </Link>
      ))}
    </nav>
  )
}
