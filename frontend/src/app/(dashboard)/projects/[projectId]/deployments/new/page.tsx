import Link from '@/components/app/link'
import { Suspense } from 'react'

import { PageHeader } from '@/components/app/page-header'
import { EmptyState, ErrorState, Notice } from '@/components/app/states'
import { Time } from '@/components/app/time'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { ArchitecturePlanSchema, ArchitectureSchema, ArchitectureVersionSchema, EnvironmentSchema } from '@/lib/api/schemas'
import { apiGet } from '@/lib/api/server'
import { formatUsd } from '@/lib/format'
import { projectContext } from '@/lib/project-context'
import { teamPlaces } from '@/lib/team-places'
import { DeployForm } from './_components/deploy-form'

export const metadata = { title: 'Deploy' }

type Params = Promise<{ projectId: string }>
type Search = Promise<{ arch?: string; v?: string; environment?: string }>

export default function NewDeploymentPage({ params, searchParams }: { params: Params; searchParams: Search }) {
  return (
    <Suspense fallback={<Skeleton className="h-96 w-full rounded-xl" />}>
      <NewDeployment params={params} searchParams={searchParams} />
    </Suspense>
  )
}

const DESCRIPTION = 'Into your AWS account or onto your own server. You see every change before anything is changed.'

/** Came without a design, for example from an environment where nothing runs yet. */
async function ChooseDesign({ projectId, environment }: { projectId: string; environment?: string }) {
  const designs = await apiGet(`/projects/${projectId}/architectures`, ArchitectureSchema.array())
  if (!designs.ok) return <ErrorState failure={designs} />
  const versions = designs.data.flatMap((design) => (design.latest_version ? [{ design, version: design.latest_version }] : []))
  if (!versions.length)
    return (
      <EmptyState
        title="There is no design yet"
        action={
          <Button asChild>
            <Link href={`/projects/${projectId}`}>To the repositories</Link>
          </Button>
        }
      >
        Analyze a commit of a repository first. CloudPilot proposes a design from what it finds.
      </EmptyState>
    )
  return (
    <section aria-labelledby="which" className="max-w-3xl space-y-3">
      <h2 id="which" className="text-lg font-semibold">
        Which design?
      </h2>
      <ul className="divide-y rounded-xl border">
        {versions.map(({ design, version }) => (
          <li key={design.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 px-4 py-3">
            <div className="min-w-0 flex-1 basis-60">
              <h3 className="font-medium">{design.name}</h3>
              <p className="text-sm text-muted-foreground">
                Version {version.version_number}, <Time at={version.created_at} />
                {version.monthly_cost ? `, about ${formatUsd(version.monthly_cost)} a month` : ''}
              </p>
            </div>
            <Button asChild variant="outline">
              <Link
                href={`/projects/${projectId}/deployments/new?arch=${design.id}&v=${version.version_number}${environment ? `&environment=${environment}` : ''}`}
              >
                Use it<span className="sr-only">: {design.name}</span>
              </Link>
            </Button>
          </li>
        ))}
      </ul>
    </section>
  )
}

async function NewDeployment({ params, searchParams }: { params: Params; searchParams: Search }) {
  const [{ projectId }, { arch, v, environment }] = await Promise.all([params, searchParams])
  if (!arch || !v)
    return (
      <>
        <PageHeader title="Deploy" description={DESCRIPTION} />
        <ChooseDesign projectId={projectId} environment={environment} />
      </>
    )
  const [version, context, environments] = await Promise.all([
    apiGet(`/architectures/${encodeURIComponent(arch)}/versions/${encodeURIComponent(v)}`, ArchitectureVersionSchema),
    projectContext(projectId),
    apiGet(`/projects/${projectId}/environments`, EnvironmentSchema.array())
  ])
  if (!version.ok) return <ErrorState failure={version} />
  if (!context.ok) return <ErrorState failure={context} />
  if (!environments.ok) return <ErrorState failure={environments} />
  const plan = ArchitecturePlanSchema.safeParse(version.data.architecture_data)
  const places = await teamPlaces(context.data.project.team_id, context.data.project.client_id)

  return (
    <>
      <PageHeader title="Deploy" description={DESCRIPTION} />
      {!plan.success || !plan.data.automated ? (
        <Notice tone="warning" title="CloudPilot cannot deploy this design by itself yet">
          <Link href={`/projects/${projectId}/architectures/${arch}/versions/${v}`} className="underline underline-offset-4">
            Back to the design
          </Link>
        </Notice>
      ) : !context.data.canDeploy ? (
        <Notice tone="warning" title="Your role does not deploy here">
          Ask a developer or an admin of the team.
        </Notice>
      ) : (
        <section aria-label="Deploy" className="max-w-3xl rounded-xl border p-4 sm:p-5">
          <DeployForm
            projectId={projectId}
            versionId={version.data.id}
            environments={environments.data}
            places={places}
            chosen={environment}
          />
        </section>
      )}
    </>
  )
}
