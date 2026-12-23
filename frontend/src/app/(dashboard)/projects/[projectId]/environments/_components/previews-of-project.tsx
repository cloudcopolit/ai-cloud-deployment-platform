'use client'

import { useRouter } from 'next/navigation'

import { Section } from '@/components/app/section'
import { PreviewList } from '@/components/deployments/preview-list'
import type { Preview } from '@/lib/api/schemas'

/** Small copies that come and go with pull requests, apart from the environments people made. */
export function PreviewsOfProject(props: { projectId: string; previews: Preview[]; canDeploy: boolean }) {
  const router = useRouter()
  return (
    <Section id="previews" title="Copies for pull requests">
      <PreviewList {...props} onChange={() => router.refresh()} />
    </Section>
  )
}
