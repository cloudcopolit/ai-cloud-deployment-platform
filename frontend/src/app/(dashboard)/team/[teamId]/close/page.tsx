import { Suspense } from 'react'

import { PageHeader } from '@/components/app/page-header'
import { ErrorState } from '@/components/app/states'
import { Skeleton } from '@/components/ui/skeleton'
import { ClosingSchema, TeamSchema } from '@/lib/api/schemas'
import { apiGet } from '@/lib/api/server'
import { CloseTeam } from './_components/close-team'

export const metadata = { title: 'Close the team' }

type Params = Promise<{ teamId: string }>

export default function ClosePage({ params }: { params: Params }) {
  return (
    <Suspense fallback={<Skeleton className="h-96 w-full rounded-xl" />}>
      <CloseContent params={params} />
    </Suspense>
  )
}

async function CloseContent({ params }: { params: Params }) {
  const { teamId } = await params
  const [team, closing] = await Promise.all([
    apiGet(`/teams/${teamId}`, TeamSchema),
    apiGet(`/teams/${teamId}/closing`, ClosingSchema)
  ])
  if (!team.ok) return <ErrorState failure={team} />
  if (!closing.ok) return <ErrorState failure={closing} />
  return (
    <>
      <PageHeader
        title={`Close ${team.data.name}`}
        description="The end of the team for everybody in it. You decide first what happens to everything that runs."
      />
      <CloseTeam team={team.data} closing={closing.data} />
    </>
  )
}
