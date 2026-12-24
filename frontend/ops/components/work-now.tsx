'use client'

import { ErrorState } from '@/components/app/states'
import type { Schemas } from '~/lib/api'
import { useNow } from '~/lib/live'
import { WorkTable } from './work-table'

/** The work of all customers, while it goes on. */
export function WorkNow({ path, initial }: { path: string; initial: Schemas['WorkRow'][] }) {
  const { now, failure } = useNow(path, initial)
  return (
    <>
      {failure ? <ErrorState failure={failure} /> : null}
      <WorkTable rows={now} label="Work" empty="Nothing fits." />
    </>
  )
}
