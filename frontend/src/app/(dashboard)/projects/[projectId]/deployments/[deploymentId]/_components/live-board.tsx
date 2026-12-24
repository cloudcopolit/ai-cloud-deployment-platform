'use client'

import { useMemo } from 'react'

import { Section } from '@/components/app/section'
import { ErrorState } from '@/components/app/states'
import { LiveDrawing } from '@/components/architecture/live-drawing'
import { Skeleton } from '@/components/ui/skeleton'
import { ArchitecturePlanSchema, ArchitectureVersionSchema, type Deployment } from '@/lib/api/schemas'
import { useLive } from '@/lib/query/use-live'
import { useText } from '#text'

/**
 * The design of this deployment while it is made. Each part says what the steps reported about it:
 * nothing here is counted by a clock. Shown from the approval on, never beside the decision.
 */
export function LiveBoard({ deployment }: { deployment: Deployment }) {
  const { data, failure } = useLive({
    path: `/architectures/${deployment.architecture_id}/versions/${deployment.architecture_version}`,
    schema: ArchitectureVersionSchema
  })
  const plan = useMemo(() => (data ? ArchitecturePlanSchema.safeParse(data.architecture_data).data : undefined), [data])
  const t = useText()
  // a design saved in a form that this page does not know; the steps below say everything
  if (data && !plan) return null
  return (
    <Section id="board" title={deployment.terminal ? t('What was made') : t('What is being made')}>
      {plan ? (
        <LiveDrawing deployment={deployment} plan={plan} />
      ) : failure ? (
        <ErrorState failure={failure} />
      ) : (
        <Skeleton className="h-80 rounded-xl" />
      )}
    </Section>
  )
}
