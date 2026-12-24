import { Suspense } from 'react'

import { PageHeader } from '@/components/app/page-header'
import { ErrorState } from '@/components/app/states'
import { Stepper } from '@/components/app/stepper'
import { Skeleton } from '@/components/ui/skeleton'
import { apiGet } from '@/lib/api/server'
import { ActivitySchema, AnalysisJobSchema, ArchitectureSchema, RepositorySchema } from '@/lib/api/schemas'
import { homeRegion } from '@/lib/team-places'
import { AnalysisLive } from './_components/analysis-live'

export const metadata = { title: 'Analysis' }

type Params = Promise<{ projectId: string; repoId: string; analysisId: string }>

export default function AnalysisPage({ params }: { params: Params }) {
  return (
    <Suspense fallback={<Skeleton className="h-96 w-full rounded-xl" />}>
      <AnalysisContent params={params} />
    </Suspense>
  )
}

async function AnalysisContent({ params }: { params: Params }) {
  const { projectId, repoId, analysisId } = await params
  const [job, activity, repo, architectures, home] = await Promise.all([
    apiGet(`/analyses/${analysisId}`, AnalysisJobSchema),
    apiGet(`/analyses/${analysisId}/activity`, ActivitySchema),
    apiGet(`/repositories/${repoId}`, RepositorySchema),
    apiGet(`/projects/${projectId}/architectures`, ArchitectureSchema.array()),
    homeRegion(projectId)
  ])
  if (!job.ok) return <ErrorState failure={job} />
  if (!activity.ok) return <ErrorState failure={activity} />
  if (!repo.ok) return <ErrorState failure={repo} />
  const basePath = `/projects/${projectId}/repositories/${repoId}`
  // the newest proposal made from this analysis, if any
  const latest = architectures.ok
    ? architectures.data.map((a) => a.latest_version).find((v) => v !== null && v.source_analysis_id === analysisId)
    : undefined
  const architectureHref = latest
    ? `/projects/${projectId}/architectures/${latest.architecture_id}/versions/${latest.version_number}`
    : null

  return (
    <>
      <PageHeader
        title="Analysis"
        description={
          <>
            What <span className="break-all">{`${repo.data.owner}/${repo.data.name}`}</span> needs to run
          </>
        }
      />
      <Stepper
        steps={[
          { label: 'Code', state: 'done', href: basePath },
          { label: 'Analysis', state: 'current' },
          { label: 'Design', state: 'todo', href: architectureHref ?? undefined },
          { label: 'Deployment', state: 'todo' }
        ]}
      />
      <AnalysisLive
        initialJob={job.data}
        initialActivity={activity.data}
        repository={{ host: repo.data.host, url: repo.data.url }}
        basePath={basePath}
        projectId={projectId}
        architectureHref={architectureHref}
        home={home}
      />
    </>
  )
}
