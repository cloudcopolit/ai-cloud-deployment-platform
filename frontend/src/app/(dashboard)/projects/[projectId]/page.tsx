import Link from '@/components/app/link'
import { Suspense } from 'react'
import { Lock } from 'lucide-react'

import { Disclosure } from '@/components/app/disclosure'
import { PageHeader } from '@/components/app/page-header'
import { Section } from '@/components/app/section'
import { EmptyState, ErrorState, Notice } from '@/components/app/states'
import { Time } from '@/components/app/time'
import { SmallMap } from '@/components/architecture/small-map'
import { WhatChanged, WhatRuns } from '@/components/deployments/live-overview'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import {
  ArchitectureSchema,
  CodeAccessSchema,
  GitHubAccessSchema,
  OverviewSchema,
  ProjectSchema,
  RepositorySchema,
  type Architecture,
  type Repository
} from '@/lib/api/schemas'
import { apiGet } from '@/lib/api/server'
import { formatUsd } from '@/lib/format'
import { HOSTS } from '@/lib/hosts'
import { may } from '@/lib/permissions'
import { ConnectRepositoryForm } from './_components/connect-repository-form'
import { ProjectTabs } from './_components/project-tabs'

export const metadata = { title: 'Project' }

export default function ProjectPage({ params }: { params: Promise<{ projectId: string }> }) {
  return (
    <Suspense
      fallback={
        <div role="status" className="space-y-6">
          <span className="sr-only">Loading the project</span>
          <Skeleton className="h-8 w-48" />
          <Skeleton className="h-48 rounded-xl" />
        </div>
      }
    >
      <ProjectContent params={params} />
    </Suspense>
  )
}

/** The form with what this person can open already. Both answers can take a moment. */
async function Connecting({ projectId, teamId }: { projectId: string; teamId: string }) {
  const [github, gitlab] = await Promise.all([
    apiGet('/github/access', GitHubAccessSchema),
    apiGet(`/teams/${teamId}/gitlab`, CodeAccessSchema)
  ])
  return (
    <ConnectRepositoryForm
      projectId={projectId}
      teamId={teamId}
      gitlab={gitlab.ok ? gitlab.data : null}
      installGitHubApp={github.ok && !github.data.app_installations ? github.data.app_install_url : null}
    />
  )
}

function Code({ project, repositories }: { project: string; repositories: Repository[] }) {
  return (
    <ul className="divide-y rounded-xl border">
      {repositories.map((r) => (
        <li key={r.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 px-4 py-3">
          <div className="min-w-0 flex-1 basis-64">
            <h3 className="flex items-center gap-2 font-medium">
              <Link href={`/projects/${project}/repositories/${r.id}`} className="break-words underline-offset-4 hover:underline">
                {r.owner}/{r.name}
              </Link>
              {r.is_private ? <Lock className="size-3.5 shrink-0 text-muted-foreground" aria-label="Private" /> : null}
            </h3>
            <p className="text-sm text-muted-foreground">
              {HOSTS[r.host].name}, branch <span className="font-mono">{r.deployment_branch ?? r.default_branch}</span>, read{' '}
              <Time at={r.last_synced_at} />
            </p>
          </div>
          <Button asChild variant="outline">
            <Link href={`/projects/${project}/repositories/${r.id}`}>
              Analyze a commit<span className="sr-only"> of {r.name}</span>
            </Link>
          </Button>
        </li>
      ))}
    </ul>
  )
}

function Designs({ project, designs }: { project: string; designs: Architecture[] }) {
  const shown = designs.flatMap((design) => (design.latest_version ? [{ design, version: design.latest_version }] : []))
  const newest = shown.toSorted((a, b) => b.version.created_at.localeCompare(a.version.created_at)).at(0)
  return (
    <ul className="divide-y rounded-xl border">
      {shown.map(({ design, version }) => {
        const href = `/projects/${project}/architectures/${design.id}/versions/${version.version_number}`
        return (
          <li key={design.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 px-4 py-3">
            {/* one drawing is enough: the one people work on */}
            {design === newest?.design ? <SmallMap data={version.architecture_data} /> : null}
            <div className="min-w-0 flex-1 basis-64">
              <h3 className="font-medium">
                <Link href={href} className="underline-offset-4 hover:underline">
                  {design.name}
                </Link>
              </h3>
              <p className="text-sm text-muted-foreground">
                Version {version.version_number}, <Time at={version.created_at} />
                {version.monthly_cost ? `, about ${formatUsd(version.monthly_cost)} a month` : ''}
              </p>
            </div>
            <Button asChild variant="outline">
              <Link href={href}>
                Open the design<span className="sr-only"> {design.name}</span>
              </Link>
            </Button>
          </li>
        )
      })}
    </ul>
  )
}

async function ProjectContent({ params }: { params: Promise<{ projectId: string }> }) {
  const { projectId } = await params
  const [project, repositories, designs, overview] = await Promise.all([
    apiGet(`/projects/${projectId}`, ProjectSchema),
    apiGet(`/projects/${projectId}/repositories`, RepositorySchema.array()),
    apiGet(`/projects/${projectId}/architectures`, ArchitectureSchema.array()),
    apiGet(`/overview?project_id=${projectId}`, OverviewSchema)
  ])
  if (!project.ok) return <ErrorState failure={project} />
  const p = project.data
  const connect = may(p, 'connections') && p.status === 'ACTIVE'
  const code = repositories.ok ? repositories.data : []
  const page = overview.ok ? overview.data : null
  const connecting = (
    <Suspense fallback={<Skeleton className="h-24" />}>
      <Connecting projectId={p.id} teamId={p.team_id} />
    </Suspense>
  )

  return (
    <>
      <PageHeader
        title={p.name}
        description={
          p.client_name || p.description ? (
            <>
              {p.client_name ? (
                <>
                  For <bdi>{p.client_name}</bdi>.{' '}
                </>
              ) : null}
              {p.description}
            </>
          ) : undefined
        }
        actions={
          may(p, 'details') ? (
            <Button asChild variant="outline">
              <Link href={`/projects/${p.id}/handover`}>Handover sheet</Link>
            </Button>
          ) : null
        }
      />
      <ProjectTabs projectId={p.id} />
      {p.status === 'ARCHIVED' ? (
        <Notice title="This project is archived">It keeps its history but accepts no new work.</Notice>
      ) : null}
      {page ? <WhatRuns initial={page} project={projectId} /> : null}

      <Section id="repositories" title="Repositories">
        {!repositories.ok ? <ErrorState failure={repositories} /> : null}
        {code.length ? <Code project={p.id} repositories={code} /> : null}
        {repositories.ok && !code.length && !connect ? (
          <EmptyState title="No repository is connected">An admin or owner of the team can connect one.</EmptyState>
        ) : null}
        {connect && code.length ? <Disclosure title="Connect another repository">{connecting}</Disclosure> : null}
        {connect && !code.length ? <div className="rounded-xl border p-4">{connecting}</div> : null}
      </Section>

      {designs.ok && designs.data.length ? (
        <Section id="designs" title="Designs">
          <Designs project={p.id} designs={designs.data} />
        </Section>
      ) : null}
      {page ? <WhatChanged initial={page} project={projectId} /> : null}
    </>
  )
}
