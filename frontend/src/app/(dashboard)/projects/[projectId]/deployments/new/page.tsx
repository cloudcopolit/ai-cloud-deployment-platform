import Link from 'next/link'
import { Suspense } from 'react'

import { PageHeader } from '@/components/app/page-header'
import { ErrorState, Notice } from '@/components/app/states'
import { Skeleton } from '@/components/ui/skeleton'
import {
  ArchitecturePlanSchema,
  ArchitectureVersionSchema,
  AwsAccountSchema,
  EnvironmentSchema
} from '@/lib/api/schemas'
import { apiGet } from '@/lib/api/server'
import { projectContext } from '@/lib/project-context'
import { DeployForm } from './_components/deploy-form'

export const metadata = { title: 'Deploy' }

type Params = Promise<{ projectId: string }>
type Search = Promise<{ arch?: string; v?: string }>

export default function NewDeploymentPage({ params, searchParams }: { params: Params; searchParams: Search }) {
  return (
    <Suspense fallback={<Skeleton className="h-96 w-full rounded-2xl" />}>
      <NewDeployment params={params} searchParams={searchParams} />
    </Suspense>
  )
}

async function NewDeployment({ params, searchParams }: { params: Params; searchParams: Search }) {
  const [{ projectId }, { arch, v }] = await Promise.all([params, searchParams])
  if (!arch || !v) {
    return (
      <Notice tone="warning" title="Choose an architecture first">
        Open an architecture version and use “Deploy this architecture”.
      </Notice>
    )
  }
  const [version, context, environments] = await Promise.all([
    apiGet(`/architectures/${encodeURIComponent(arch)}/versions/${encodeURIComponent(v)}`, ArchitectureVersionSchema),
    projectContext(projectId),
    apiGet(`/projects/${projectId}/environments`, EnvironmentSchema.array())
  ])
  if (!version.ok) return <ErrorState failure={version} />
  if (!context.ok) return <ErrorState failure={context} />
  if (!environments.ok) return <ErrorState failure={environments} />
  const { project, canDeploy } = context.data
  const plan = ArchitecturePlanSchema.safeParse(version.data.architecture_data)
  const accounts = await apiGet(`/teams/${project.team_id}/aws-accounts`, AwsAccountSchema.array())
  const architectureHref = `/projects/${projectId}/architectures/${arch}/versions/${v}`

  return (
    <>
      <PageHeader
        title="Deploy"
        crumbs={[
          { label: 'Overview', href: '/dashboard' },
          { label: project.name, href: `/projects/${projectId}` },
          { label: `Architecture v${v}`, href: architectureHref },
          { label: 'Deploy' }
        ]}
        description="Into your own AWS account, with your approval before anything changes."
      />
      {!plan.success || !plan.data.automated ? (
        <Notice tone="warning" title="CloudPilot cannot deploy this design by itself yet">
          <Link href={architectureHref} className="underline underline-offset-4">
            Back to the architecture
          </Link>
        </Notice>
      ) : !canDeploy ? (
        <Notice tone="warning" title="An admin or owner of the team has to deploy">
          A deployment changes the team&apos;s AWS account.
        </Notice>
      ) : (
        <section aria-label="Deploy" className="max-w-3xl rounded-2xl border bg-card p-5">
          <DeployForm
            projectId={projectId}
            versionId={version.data.id}
            environments={environments.data}
            accounts={accounts.ok ? accounts.data.filter((a) => a.status === 'ACTIVE') : []}
          />
        </section>
      )}
    </>
  )
}
