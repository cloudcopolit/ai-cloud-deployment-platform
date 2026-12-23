import { useRouter } from 'next/navigation'
import { useEffect, useState } from 'react'
import { ArrowDownRight, ArrowUpRight, Moon } from 'lucide-react'

import { Disclosure } from '@/components/app/disclosure'
import { ErrorState } from '@/components/app/states'
import { Panel } from '@/components/deployments/panel'
import { SettingChanges } from '@/components/deployments/setting-changes'
import { Button } from '@/components/ui/button'
import { apiFetch } from '@/lib/api/client'
import type { ApiFailure, ApiResult } from '@/lib/api/result'
import { AdviceListSchema, AdviceUsedSchema, type Advice, type AdviceList, type Environment } from '@/lib/api/schemas'
import { waitFor } from '@/lib/observe/read'
import { may } from '@/lib/permissions'

const ICON = { larger: ArrowUpRight, smaller: ArrowDownRight, hours: Moon }

/** Too small, too large, or running for nobody: from a week of numbers, by rules (ADR-077). */
export function AdvicePanel({ environment }: { environment: Environment }) {
  const [answer, setAnswer] = useState<ApiResult<AdviceList> | null>(null)
  const path = `/environments/${environment.id}/advice`

  useEffect(() => {
    const stop = new AbortController()
    const ask = (body: { reading_id?: string }) => apiFetch(path, AdviceListSchema, { method: 'POST', body, signal: stop.signal })
    void waitFor(
      () => ask({}),
      (last) => ask({ reading_id: last.reading_id ?? undefined }),
      stop.signal
    )
      .then((found) => {
        if (!stop.signal.aborted) setAnswer(found)
      })
      .catch(() => undefined)
    return () => stop.abort()
  }, [path])

  return (
    <Panel
      title="Does the size fit?"
      description="Too small, too large, or running for nobody: from the numbers of the last week."
    >
      {!answer ? <p className="text-sm text-muted-foreground">Reading the numbers…</p> : null}
      {answer && !answer.ok ? <ErrorState failure={answer} /> : null}
      {answer?.ok ? <Found environment={environment} path={path} found={answer.data} /> : null}
    </Panel>
  )
}

function Found({ environment, path, found }: { environment: Environment; path: string; found: AdviceList }) {
  if (found.advice.length) {
    return (
      // closed: what is below does not move when the numbers arrive
      <Disclosure
        title={found.advice.length === 1 ? 'One suggestion' : `${found.advice.length} suggestions`}
        count={found.advice[0]?.title}
      >
        <ul className="divide-y">
          {found.advice.map((advice) => (
            <Item key={advice.key} environment={environment} path={path} advice={advice} />
          ))}
        </ul>
      </Disclosure>
    )
  }
  return (
    <p className="text-sm">
      {found.enough
        ? 'It fits. Nothing here is close to its limit, and nothing is much too large.'
        : found.days >= 0.1
          ? `There are numbers of ${found.days} days so far. Advice needs three.`
          : 'There are no numbers yet. Advice needs three days of them.'}
    </p>
  )
}

function Item({ environment, path, advice }: { environment: Environment; path: string; advice: Advice }) {
  const router = useRouter()
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<ApiFailure | null>(null)
  const Icon = ICON[advice.kind]

  async function use() {
    setBusy(true)
    setFailure(null)
    const made = await apiFetch(`${path}/use`, AdviceUsedSchema, { method: 'POST', body: { changes: advice.wanted } })
    setBusy(false)
    if (!made.ok) return setFailure(made)
    router.push(`/projects/${environment.project_id}/deployments/${made.data.deployment_id}`)
  }

  return (
    <li className="grid gap-x-8 gap-y-3 py-4 first:pt-4 last:pb-0 md:grid-cols-[minmax(0,1fr)_18rem]">
      <div className="flex gap-3">
        <Icon className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
        <div className="min-w-0 space-y-1 text-sm">
          <h3 className="font-medium">{advice.title}</h3>
          <p className="text-muted-foreground">{advice.why}</p>
        </div>
      </div>
      <div className="space-y-3">
        <SettingChanges changes={advice.changes} before={advice.monthly_before} after={advice.monthly_after} />
        {failure ? <ErrorState failure={failure} /> : null}
        {advice.not_possible ? (
          <p className="text-sm text-muted-foreground">{advice.not_possible}</p>
        ) : advice.kind === 'hours' ? (
          <Button asChild variant="outline" size="sm">
            <a href="#working-hours">Choose the hours</a>
          </Button>
        ) : may(environment, 'deploy') ? (
          <Button variant="outline" size="sm" onClick={() => void use()} disabled={busy}>
            {busy ? 'Making the plan…' : 'Make the plan'}
            <span className="sr-only">: {advice.title}</span>
          </Button>
        ) : null}
      </div>
    </li>
  )
}
