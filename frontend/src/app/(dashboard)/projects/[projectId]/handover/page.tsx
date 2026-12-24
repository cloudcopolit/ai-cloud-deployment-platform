import Link from '@/components/app/link'
import { Suspense } from 'react'

import { PageHeader } from '@/components/app/page-header'
import { PrintButton } from '@/components/app/print-button'
import { EmptyState, ErrorState } from '@/components/app/states'
import { Time } from '@/components/app/time'
import { Skeleton } from '@/components/ui/skeleton'
import { HandoverSchema, type HandoverEnvironment } from '@/lib/api/schemas'
import { apiGet } from '@/lib/api/server'
import { formatUsd, shortSha } from '@/lib/format'

export const metadata = { title: 'Handover' }

type Params = Promise<{ projectId: string }>

export default function HandoverPage({ params }: { params: Params }) {
  return (
    <Suspense fallback={<Skeleton className="h-96 w-full rounded-xl" />}>
      <Handover params={params} />
    </Suspense>
  )
}

/** For whoever looks after a project from now on, with CloudPilot or without it. */
async function Handover({ params }: { params: Params }) {
  const { projectId } = await params
  const answer = await apiGet(`/projects/${projectId}/handover`, HandoverSchema)
  if (!answer.ok) return <ErrorState failure={answer} />
  const h = answer.data
  return (
    <>
      <PageHeader
        title={<>Handover of {h.project}</>}
        description={
          <>
            {h.client ? `For ${h.client}, by ${h.team}` : `By ${h.team}`}, as it was <Time at={h.at} show="exact" />.
            {h.description ? ` ${h.description}` : ''}
          </>
        }
        actions={<PrintButton />}
      />
      <section aria-labelledby="code" className="space-y-2">
        <h2 id="code" className="text-lg font-semibold">
          Where the code is
        </h2>
        {h.repositories.length ? (
          <ul className="space-y-1 text-sm">
            {h.repositories.map((r) => (
              <li key={r.url}>
                <a href={r.url} className="break-all underline underline-offset-4">
                  {r.url}
                </a>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-muted-foreground">No repository is connected.</p>
        )}
      </section>
      {h.environments.length ? (
        h.environments.map((environment) => <Environment key={environment.id} project={projectId} environment={environment} />)
      ) : (
        <EmptyState title="Nothing to hand over yet">This project has no environment you may look into.</EmptyState>
      )}
      <section aria-labelledby="go-on" className="space-y-2 border-t pt-4 text-sm">
        <h2 id="go-on" className="text-lg font-semibold">
          How to go on
        </h2>
        <ol className="max-w-prose list-decimal space-y-1.5 ps-5">
          <li>
            With CloudPilot: the new people join the team, or are invited to this client only. Nothing else changes, and what runs
            is not touched.
          </li>
          <li>
            Without CloudPilot: detach each environment at the end of its page. It goes on in the same place, and its parts are
            where this sheet says.
          </li>
          <li>
            Whoever stops working on it loses their role in the team, at{' '}
            {h.repositories[0]?.url.includes('gitlab') ? 'GitLab' : 'GitHub'} and in the AWS account or on the server.
          </li>
          <li>Give every secret a new value once the people who knew it have left.</li>
        </ol>
      </section>
    </>
  )
}

function Fact({ name, children }: { name: string; children: React.ReactNode }) {
  return (
    <div className="grid gap-x-4 border-t py-2 text-sm sm:grid-cols-[10rem_minmax(0,1fr)]">
      <dt className="text-muted-foreground">{name}</dt>
      <dd className="min-w-0 break-words">{children}</dd>
    </div>
  )
}

function Environment({ project, environment: e }: { project: string; environment: HandoverEnvironment }) {
  const names = (kind: 'plain' | 'secret') => e.variables.filter((v) => v.kind === kind).map((v) => v.name)
  const lists = [
    ['Variables', names('plain')],
    ['Secrets', names('secret')]
  ] as const
  return (
    <section aria-labelledby={e.id} className="rounded-xl border bg-card p-4 sm:p-5 print:break-inside-avoid">
      <h2 id={e.id} className="pb-3 text-lg font-semibold">
        {e.name}
        <span className="font-normal text-muted-foreground">, {e.size} size</span>
      </h2>
      <dl>
        <Fact name="Address">
          {e.url ? (
            <a href={e.url} className="underline underline-offset-4">
              {e.url}
            </a>
          ) : (
            'It does not run.'
          )}
        </Fact>
        {e.domain ? <Fact name="Domain">{e.domain}. Its DNS records are with the provider of the domain.</Fact> : null}
        <Fact name="Runs on">
          {e.place
            ? e.place.kind === 'aws'
              ? `AWS account ${e.place.name}${e.region ? `, ${e.region}` : ''}`
              : e.place.name
            : 'No place chosen'}
        </Fact>
        {e.commit_sha ? (
          <Fact name="Version">
            Commit <code className="font-mono text-xs">{shortSha(e.commit_sha)}</code>, since{' '}
            <Time at={e.released_at} show="exact" />
          </Fact>
        ) : null}
        {e.architecture_id && e.version_number ? (
          <Fact name="Design">
            <Link
              href={`/projects/${project}/architectures/${e.architecture_id}/versions/${e.version_number}`}
              className="underline underline-offset-4"
            >
              Version {e.version_number}: every part, why it is there, and how to run it with OpenTofu
            </Link>
          </Fact>
        ) : null}
        {e.monthly_usd === null ? null : <Fact name="AWS a month">about {formatUsd(e.monthly_usd)}, from list prices</Fact>}
        {lists.map(([name, found]) => (
          <Fact key={name} name={name}>
            {found.length ? (
              <>
                <span className="font-mono text-xs">{found.join(', ')}</span>
                {name === 'Secrets' ? (
                  <span className="block text-muted-foreground">Names only. Nobody can read the values here.</span>
                ) : null}
              </>
            ) : (
              'None'
            )}
          </Fact>
        ))}
        {e.kept.length ? (
          <Fact name="Where its parts are">
            <ul className="space-y-1">
              {e.kept.map((line) => (
                <li key={line}>{line}</li>
              ))}
            </ul>
          </Fact>
        ) : null}
      </dl>
    </section>
  )
}
