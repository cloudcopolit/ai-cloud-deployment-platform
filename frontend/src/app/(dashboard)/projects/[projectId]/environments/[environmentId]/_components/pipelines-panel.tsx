import { useState } from 'react'
import { z } from 'zod'

import { ConfirmAction } from '@/components/app/confirm-action'
import { CopyButton } from '@/components/app/copy-button'
import { Disclosure } from '@/components/app/disclosure'
import { Field } from '@/components/app/field'
import { ErrorState } from '@/components/app/states'
import { Time } from '@/components/app/time'
import { Panel } from '@/components/deployments/panel'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { apiFetch } from '@/lib/api/client'
import type { ApiFailure } from '@/lib/api/result'
import { PipelinesSchema, PipelineTrustSchema, type Environment, type Host, type Pipelines } from '@/lib/api/schemas'
import { gitlabJob, workflowStep } from '@/lib/deployments/previews'
import { HOSTS } from '@/lib/hosts'
import { may } from '@/lib/permissions'
import { useLoaded } from '@/lib/use-loaded'

function Add({ path, data, onAdded }: { path: string; data: Pipelines; onAdded: () => void }) {
  const [repository, setRepository] = useState(data.repositories[0]?.id ?? '')
  const [kind, setKind] = useState<'heads' | 'tags'>('heads')
  const [name, setName] = useState(data.repositories[0]?.default_branch ?? 'main')
  const [place, setPlace] = useState('')
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<ApiFailure | null>(null)
  const host = HOSTS[data.repositories.find((one) => one.id === repository)?.host ?? 'GITHUB'].name

  async function add(event: React.FormEvent) {
    event.preventDefault()
    setBusy(true)
    const answer = await apiFetch(path, PipelineTrustSchema, {
      method: 'POST',
      body: { repository_id: repository, ref: `refs/${kind}/${name.trim()}`, job_environment: place.trim() || null }
    })
    setBusy(false)
    setFailure(answer.ok ? null : answer)
    if (answer.ok) onAdded()
  }

  return (
    <form className="space-y-4" onSubmit={(event) => void add(event)}>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Repository">
          {(control) => (
            <Select {...control} value={repository} onChange={(event) => setRepository(event.target.value)}>
              {data.repositories.map((one) => (
                <option key={one.id} value={one.id}>
                  {one.name}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label="Runs on">
          {(control) => (
            <Select {...control} value={kind} onChange={(event) => setKind(event.target.value as 'heads' | 'tags')}>
              <option value="heads">a branch</option>
              <option value="tags">a tag</option>
            </Select>
          )}
        </Field>
        <Field label={kind === 'heads' ? 'Branch' : 'Tag'} hint="A star at the end stands for the rest, for example v*">
          {(control) => (
            <Input {...control} required value={name} maxLength={200} onChange={(event) => setName(event.target.value)} />
          )}
        </Field>
        <Field label={`Environment on ${host}`} optional hint="Then the job has to name it, and its rules there count too.">
          {(control) => <Input {...control} value={place} maxLength={255} onChange={(event) => setPlace(event.target.value)} />}
        </Field>
      </div>
      {failure ? <ErrorState failure={failure} /> : null}
      <Button type="submit" variant="outline" disabled={busy || !repository}>
        {busy ? 'Allowing…' : 'Allow this pipeline'}
      </Button>
    </form>
  )
}

/** Pipelines that may deploy here, and need no key for it. */
export function PipelinesPanel({ environment }: { environment: Environment }) {
  const path = `/environments/${environment.id}/pipelines`
  const { answer, refresh } = useLoaded(path, PipelinesSchema)
  const again = () => void refresh(new AbortController().signal)
  const manages = may(environment, 'environments')
  const used = answer?.ok ? answer.data.repositories.map((one) => one.host) : []
  const hosts: Host[] = used.length ? [...new Set(used)] : ['GITHUB']

  return (
    <Panel
      title="Pipelines"
      description="A job on GitHub Actions or GitLab CI can bring its commit here after your tests. The host signs who the job is, so there is no key to store. Whether a person approves the plan is decided above."
    >
      {!answer ? <Skeleton className="h-16" /> : null}
      {answer && !answer.ok ? <ErrorState failure={answer} /> : null}
      {answer?.ok ? (
        <>
          {answer.data.trusts.length ? (
            <ul className="divide-y rounded-xl border">
              {answer.data.trusts.map((trust) => (
                <li key={trust.id} className="flex flex-wrap items-start justify-between gap-3 p-4 text-sm">
                  <div className="min-w-0 space-y-0.5">
                    <p className="font-medium break-words">{trust.repository}</p>
                    <p dir="ltr" className="font-mono text-xs break-all">
                      {trust.ref}
                      {trust.job_environment ? ` (${trust.job_environment})` : ''}
                    </p>
                    <p className="text-xs text-muted-foreground">
                      Allowed by {trust.created_by_name ?? 'somebody who left'};{' '}
                      {trust.last_used_at ? (
                        <>
                          used <Time at={trust.last_used_at} />
                        </>
                      ) : (
                        'not used yet'
                      )}
                    </p>
                  </div>
                  {manages ? (
                    <ConfirmAction
                      strength="ask"
                      title="Stop this pipeline?"
                      consequences={
                        <p>Runs of {trust.repository} on it can no longer deploy here, also the one that runs now.</p>
                      }
                      cancel="Keep it"
                      confirm="Stop it"
                      working="Stopping…"
                      onConfirm={async () => {
                        const gone = await apiFetch(`${path}/${trust.id}`, z.unknown(), { method: 'DELETE' })
                        if (!gone.ok) return gone.message
                        again()
                      }}
                    >
                      <Button variant="outline" size="sm">
                        Stop…<span className="sr-only"> {trust.ref}</span>
                      </Button>
                    </ConfirmAction>
                  ) : null}
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-muted-foreground">No pipeline may deploy here.</p>
          )}
          {manages ? (
            <Disclosure title="Allow a pipeline" open={false}>
              <div className="pt-2">
                <Add key={answer.data.trusts.length} path={path} data={answer.data} onAdded={again} />
              </div>
            </Disclosure>
          ) : null}
          {hosts.map((host) => {
            const job = (host === 'GITLAB' ? gitlabJob : workflowStep)(answer.data.reference, answer.data.api_url)
            return (
              <Disclosure key={host} title={`The job for ${HOSTS[host].jobs}`}>
                <div className="overflow-hidden rounded-xl border">
                  <div className="flex items-center justify-between border-b bg-muted ps-3.5 pe-1.5 text-xs text-muted-foreground">
                    <span className="font-mono">{host === 'GITLAB' ? '.gitlab-ci.yml' : '.github/workflows/…'}</span>
                    <CopyButton text={job} what="the job" />
                  </div>
                  <pre
                    tabIndex={0}
                    dir="ltr"
                    aria-label={`The job for ${HOSTS[host].jobs}`}
                    className="overflow-x-auto p-3.5 font-mono text-[0.8125rem] leading-5"
                  >
                    {job}
                  </pre>
                </div>
              </Disclosure>
            )
          })}
        </>
      ) : null}
    </Panel>
  )
}
