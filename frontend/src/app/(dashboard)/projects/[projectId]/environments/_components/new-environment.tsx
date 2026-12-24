'use client'

import { useRouter } from 'next/navigation'
import { useState } from 'react'
import { Plus } from 'lucide-react'

import { useGo } from '@/components/app/link'
import { EnvironmentForm } from '@/components/deployments/environment-form'
import { Panel } from '@/components/deployments/panel'
import { Button } from '@/components/ui/button'
import type { Places } from '@/lib/places'

/** Open from the start when there is none yet. */
export function NewEnvironment({ projectId, places, taken }: { projectId: string; places: Places; taken: string[] }) {
  const router = useRouter()
  const go = useGo()
  const [open, setOpen] = useState(taken.length === 0)
  if (!open)
    return (
      <Button variant="outline" onClick={() => setOpen(true)}>
        <Plus aria-hidden /> New environment
      </Button>
    )
  return (
    <Panel
      title={taken.length ? 'New environment' : 'Make the first environment'}
      description="One running copy of this project, with its own address, database, variables and price."
    >
      <EnvironmentForm
        projectId={projectId}
        places={places}
        taken={taken}
        onCreated={(created) => {
          go(`/projects/${projectId}/environments/${created.id}`)
          router.refresh()
        }}
      />
    </Panel>
  )
}
