import { Suspense } from 'react'
import { ExternalLink, Lock } from 'lucide-react'

import { PageHeader } from '@/components/app/page-header'
import { Section } from '@/components/app/section'
import { ErrorState } from '@/components/app/states'
import { Stepper } from '@/components/app/stepper'
import { Time } from '@/components/app/time'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { AnalysisJobSchema, BranchSchema, ProjectSchema, RepositorySchema } from '@/lib/api/schemas'
import { apiGet } from '@/lib/api/server'
import { HOSTS } from '@/lib/hosts'
import { may } from '@/lib/permissions'
import { AnalysesTable } from './_components/analyses-table'
import { SourcePicker } from './_components/source-picker'

export const metadata = { title: 'Repository' }

type Params = Promise<{ projectId: string; repoId: string }>

export default function RepositoryPage({ params }: { params: Params }) {
  return (
    <Suspense fallback={<Skeleton className="h-64 w-full rounded-xl" />}>
      <RepositoryContent params={params} />
    </Suspense>
  )
}

async function RepositoryContent({ params }: { params: Params }) {
  const { projectId, repoId } = await params
  const [repo, branches, project, analyses] = await Promise.all([
    apiGet(`/repositories/${repoId}`, RepositorySchema),
    apiGet(`/repositories/${repoId}/branches`, BranchSchema.array()),
    apiGet(`/projects/${projectId}`, ProjectSchema),
    apiGet(`/repositories/${repoId}/analyses?limit=10`, AnalysisJobSchema.array())
  ])
  if (!repo.ok) return <ErrorState failure={repo} />
  if (!project.ok) return <ErrorState failure={project} />
  const r = repo.data
  const canAdmin = may(project.data, 'environments')

  return (
    <>
      <PageHeader
        title={<span className="break-all">{`${r.owner}/${r.name}`}</span>}
        description={
          <span className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
            {r.is_private ? (
              <span className="inline-flex items-center gap-1">
                <Lock className="size-3.5" aria-hidden /> Private
              </span>
            ) : (
              'Public'
            )}
            <span>
              Read from {HOSTS[r.host].name} <Time at={r.last_synced_at} />
            </span>
          </span>
        }
        actions={
          <Button asChild variant="outline">
            <a href={r.url} target="_blank" rel="noreferrer">
              Open on {HOSTS[r.host].name} <ExternalLink aria-hidden />
            </a>
          </Button>
        }
      />
      <Stepper
        steps={[
          { label: 'Code', state: 'current' },
          { label: 'Analysis', state: 'todo' },
          { label: 'Design', state: 'todo' },
          { label: 'Deployment', state: 'todo' }
        ]}
      />
      <Section id="source" title="Which code?">
        {r.branches_truncated ? <p className="text-sm text-muted-foreground">Only the first 300 branches are listed.</p> : null}
        {branches.ok ? (
          <SourcePicker
            host={HOSTS[r.host].name}
            repoId={r.id}
            projectId={projectId}
            branches={branches.data}
            canAdmin={canAdmin}
          />
        ) : (
          <ErrorState failure={branches} />
        )}
      </Section>
      <Section id="history" title="Analyses so far">
        {analyses.ok ? (
          <AnalysesTable analyses={analyses.data} base={`/projects/${projectId}/repositories/${r.id}`} />
        ) : (
          <ErrorState failure={analyses} />
        )}
      </Section>
    </>
  )
}
