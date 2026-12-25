import Link from '@/components/app/link'
import { Suspense } from 'react'

import { Cell, Cells } from '@/components/app/cells'
import { Money } from '@/components/app/money'
import { PageHeader } from '@/components/app/page-header'
import { Section } from '@/components/app/section'
import { ErrorState, Notice } from '@/components/app/states'
import { Stepper } from '@/components/app/stepper'
import { Time } from '@/components/app/time'
import { DesignEditor, TemplateToStartFrom } from '@/components/architecture/lazy-editor'
import { PartsTable, PriceTable } from '@/components/architecture/parts'
import { DesignReasonsSection } from '@/components/architecture/reasons'
import { ArchitectureStudio } from '@/components/architecture/studio'
import { InfrastructureCodeFolder } from '@/components/infrastructure/code-folder'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import {
  AnalysisJobSchema,
  ArchitecturePlanSchema,
  ArchitectureVersionSchema,
  DesignReasonsSchema,
  RepositorySchema,
  type ArchitecturePlan
} from '@/lib/api/schemas'
import { apiGet } from '@/lib/api/server'

export const metadata = { title: 'Design' }

type Params = Promise<{ projectId: string; architectureId: string; version: string }>
type Search = Promise<{ build?: string }>

export default function ArchitectureVersionPage({ params, searchParams }: { params: Params; searchParams: Search }) {
  return (
    <Suspense fallback={<Skeleton className="h-[32rem] w-full rounded-xl" />}>
      <VersionContent params={params} searchParams={searchParams} />
    </Suspense>
  )
}

async function VersionContent({ params, searchParams }: { params: Params; searchParams: Search }) {
  const [{ projectId, architectureId, version }, { build }] = await Promise.all([params, searchParams])
  const v = await apiGet(`/architectures/${architectureId}/versions/${encodeURIComponent(version)}`, ArchitectureVersionSchema)
  if (!v.ok) return <ErrorState failure={v} />
  const parsed = ArchitecturePlanSchema.safeParse(v.data.architecture_data)
  if (!parsed.success) {
    return (
      <ErrorState
        failure={{
          ok: false,
          kind: 'invalid',
          code: 'PLAN_SHAPE',
          message: 'This version was saved in a form that this page does not know.',
          status: 200
        }}
      />
    )
  }
  const plan = parsed.data
  const analysis = v.data.source_analysis_id ? await apiGet(`/analyses/${v.data.source_analysis_id}`, AnalysisJobSchema) : null
  const repoId = analysis?.ok ? analysis.data.repository_id : null
  const repo = repoId ? await apiGet(`/repositories/${repoId}`, RepositorySchema) : null
  const basePath = repoId ? `/projects/${projectId}/repositories/${repoId}` : `/projects/${projectId}`
  const deployHref = `/projects/${projectId}/deployments/new?arch=${architectureId}&v=${v.data.version_number}`
  const report = analysis?.ok ? analysis.data.report : null
  const context = {
    repository: repo?.ok ? `${repo.data.owner}/${repo.data.name}` : null,
    services: report ? report.services.length : null,
    dataStores: report ? report.data_stores.map((d) => d.engine) : [],
    recommendation: report?.recommendation?.method ?? null
  }

  const analysisHref = analysis?.ok ? `${basePath}/analyses/${analysis.data.id}` : undefined

  return (
    <>
      <PageHeader
        title={`Design, version ${v.data.version_number}`}
        description={
          context.repository ? (
            <>
              Made by the Architect agent for <span className="break-all">{context.repository}</span>
            </>
          ) : (
            'Made by the Architect agent'
          )
        }
        actions={
          plan.automated ? (
            <Button asChild size="lg">
              <Link href={deployHref}>Deploy this design</Link>
            </Button>
          ) : null
        }
      />
      <Stepper
        steps={[
          { label: 'Code', state: 'done', href: basePath },
          { label: 'Analysis', state: 'done', href: analysisHref },
          { label: 'Design', state: 'current' },
          { label: 'Deployment', state: 'todo', href: plan.automated ? deployHref : undefined }
        ]}
      />
      <Cells label="About this design">
        <Cell label="Price a month" detail={plan.automated ? `AWS price list of ${plan.cost.pricing_as_of}` : 'a rough figure'}>
          <Money usd={plan.cost.monthly_total} />
        </Cell>
        <Cell label="Region">{plan.region}</Cell>
        <Cell label="Parts">{plan.components.length}</Cell>
        <Cell label="Assumptions">
          <a href="#assumptions" className="underline underline-offset-4">
            {plan.assumptions.length}
          </a>
        </Cell>
        <Cell label="Risks">
          {plan.risks.length ? (
            <a href="#risks" className="underline underline-offset-4">
              {plan.risks.length}
            </a>
          ) : (
            'None found'
          )}
        </Cell>
        <Cell label="Made">
          <Time at={v.data.created_at} />
        </Cell>
      </Cells>
      {plan.automated ? null : (
        <Notice tone="warning" title="A sketch: CloudPilot cannot deploy this one">
          CloudPilot deploys services, workers and static sites with PostgreSQL or MySQL and a cache. This design needs something
          else; the assumptions below say what. Its prices are rough figures.
        </Notice>
      )}

      <Section id="diagram" title="The parts and how they connect">
        <ArchitectureStudio plan={plan} context={context} autoplay={build === '1'} />
      </Section>
      <Section id="components" title="Why each part is there">
        <PartsTable parts={plan.components} />
      </Section>
      <Section id="price" title="What it costs">
        <PriceTable cost={plan.cost} />
      </Section>
      <Suspense fallback={<Skeleton className="h-64 w-full rounded-xl" />}>
        <Reasons path={`/architectures/${architectureId}/versions/${v.data.version_number}/reasons`} />
      </Suspense>

      <div className="grid gap-x-10 gap-y-8 lg:grid-cols-2">
        <Section id="assumptions" title="What we assumed">
          <Assumptions plan={plan} />
        </Section>
        <Section id="security" title="How it is protected">
          <Protection plan={plan} />
        </Section>
      </div>
      {plan.risks.length ? (
        <Section id="risks" title="Risks">
          <ul className="divide-y rounded-xl border">
            {plan.risks.map((risk) => (
              <li key={risk.code + risk.message} className="space-y-1 px-4 py-3 text-sm">
                <p>{risk.message}</p>
                {risk.suggested_action ? <p className="text-muted-foreground">{risk.suggested_action}</p> : null}
              </li>
            ))}
          </ul>
        </Section>
      ) : null}

      <Section id="change" title="Change it">
        <DesignEditor projectId={projectId} architectureId={architectureId} versionNumber={v.data.version_number} plan={plan} />
      </Section>
      <Section id="code" title={plan.automated ? 'Terraform code' : 'Take it with you'}>
        {plan.automated ? (
          <>
            <p className="max-w-prose text-sm text-muted-foreground">
              This design as OpenTofu code, in the smallest size. It makes the same resources as CloudPilot does, and runs without
              CloudPilot. A deployment has the code with its own sizes and values.
            </p>
            <InfrastructureCodeFolder
              path={`/architectures/${architectureId}/versions/${v.data.version_number}/code`}
              title="Read the code"
            />
          </>
        ) : (
          <TemplateToStartFrom architectureId={architectureId} versionNumber={v.data.version_number} />
        )}
      </Section>
    </>
  )
}

async function Reasons({ path }: { path: string }) {
  const reasons = await apiGet(path, DesignReasonsSchema)
  return reasons.ok ? <DesignReasonsSection reasons={reasons.data} /> : <ErrorState failure={reasons} />
}

function Assumptions({ plan }: { plan: ArchitecturePlan }) {
  if (!plan.assumptions.length) return <p className="text-sm text-muted-foreground">Nothing.</p>
  return (
    <ul className="list-disc space-y-2 ps-5 text-sm">
      {plan.assumptions.map((one) => (
        <li key={one.statement}>
          {one.statement}
          {one.confirmed_by_user ? <span className="text-muted-foreground"> (you confirmed it)</span> : null}
        </li>
      ))}
    </ul>
  )
}

function Protection({ plan }: { plan: ArchitecturePlan }) {
  const { security } = plan
  const rows: [string, string][] = [
    ['Network', security.network_isolation],
    ['Secrets', security.secrets_strategy],
    [
      'Encryption',
      `${security.encryption_at_rest ? 'on' : 'off'} where data is stored, ${security.encryption_in_transit ? 'on' : 'off'} on its way`
    ],
    ['Open to the internet', security.public_endpoints.join(', ') || 'nothing'],
    ...(security.least_privilege_notes ? ([['Rights', security.least_privilege_notes]] as [string, string][]) : [])
  ]
  return (
    <dl className="space-y-2 text-sm">
      {rows.map(([label, text]) => (
        <div key={label} className="grid gap-x-4 sm:grid-cols-[9rem_minmax(0,1fr)]">
          <dt className="text-muted-foreground">{label}</dt>
          <dd className="break-words">{text}</dd>
        </div>
      ))}
    </dl>
  )
}
