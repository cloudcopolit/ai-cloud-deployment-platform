'use client'

import { useRouter } from 'next/navigation'
import { useId, useState } from 'react'

import { useGo } from '@/components/app/link'
import { ConfirmAction } from '@/components/app/confirm-action'
import { Section } from '@/components/app/section'
import { ErrorState, Notice } from '@/components/app/states'
import { JobBadge } from '@/components/app/status-badge'
import { Time } from '@/components/app/time'
import { WhatToDo } from '@/components/guide/what-to-do'
import { CodeProposalSection } from '@/components/infrastructure/code-proposal'
import { Button } from '@/components/ui/button'
import { apiFetch } from '@/lib/api/client'
import type { ApiFailure } from '@/lib/api/result'
import { ActivitySchema, AnalysisJobSchema, type Activity, type AnalysisJob, type Host } from '@/lib/api/schemas'
import { shortSha } from '@/lib/format'
import { useLive } from '@/lib/query/use-live'
import { cn } from '@/lib/utils'
import { useTurned } from '@/lib/use-turned'
import { ActivityView } from './activity-view'
import { ArchitectHandoff } from './architect-handoff'
import { GivenAnswers } from './given-answers'
import { QuestionCard } from './question-card'
import { ReportView } from './report-view'

type Props = {
  initialJob: AnalysisJob
  initialActivity: Activity
  repository: { host: Host; url: string }
  basePath: string
  projectId: string
  architectureHref: string | null
  home: string
}

const STATUS_SENTENCE: Record<string, string> = {
  QUEUED: 'It starts in a moment.',
  RUNNING: 'The agents are working.',
  SUCCESS: 'Analysis finished.',
  BLOCKED: 'Analysis finished, but a question has to be answered before there can be a design.',
  FAILED: 'Analysis failed.',
  TIMED_OUT: 'Analysis ran out of time.',
  CANCELLED: 'Analysis was cancelled.'
}

function AnswersForm({ job, basePath }: { job: AnalysisJob; basePath: string }) {
  const go = useGo()
  const formId = useId()
  const questions = job.report?.missing_info ?? []
  const [answers, setAnswers] = useState<Record<string, string>>({})
  const [failure, setFailure] = useState<ApiFailure | null>(null)
  const [busy, setBusy] = useState(false)
  if (!questions.length) return null
  const stopped = job.status === 'BLOCKED'

  async function submit(event: React.FormEvent) {
    event.preventDefault()
    setBusy(true)
    const body = Object.fromEntries(Object.entries(answers).filter(([, v]) => v.trim()))
    const res = await apiFetch(`/analyses/${job.id}/answers`, AnalysisJobSchema, {
      method: 'POST',
      body: { answers: body }
    })
    setBusy(false)
    if (!res.ok) return setFailure(res)
    go(`${basePath}/analyses/${res.data.id}`)
  }

  return (
    <form
      onSubmit={submit}
      className={cn('space-y-4 rounded-xl border p-4 sm:p-5', stopped && 'border-s-4 border-s-warning')}
      aria-labelledby={`${formId}-t`}
    >
      <h2 id={`${formId}-t`} className="text-lg font-semibold">
        {stopped ? 'Only you know this' : 'We assumed something here. Is it right?'}
      </h2>
      {questions.map((question) => (
        <QuestionCard
          key={question.key}
          question={question}
          value={answers[question.key] ?? ''}
          onChange={(value) => setAnswers((all) => ({ ...all, [question.key]: value }))}
        />
      ))}
      {failure ? <ErrorState failure={failure} /> : null}
      <Button type="submit" size="lg" disabled={busy}>
        {busy ? 'Starting…' : 'Analyze again with these answers'}
      </Button>
    </form>
  )
}

export function AnalysisLive({ initialJob, initialActivity, repository, basePath, projectId, architectureHref, home }: Props) {
  const router = useRouter()
  const path = `/analyses/${initialJob.id}`
  const live = useLive({ path, schema: AnalysisJobSchema, initial: initialJob, live: (now) => !now?.terminal })
  const job = live.data ?? initialJob
  const told = useLive({ path: `${path}/activity`, schema: ActivitySchema, initial: initialActivity, live: !job.terminal })
  const activity = told.data ?? initialActivity
  const failure = live.failure ?? told.failure
  // the stepper, its links and the last words of the agents come from the server once the job ends
  useTurned(job.terminal, router.refresh)

  async function cancel() {
    const res = await apiFetch(`${path}/cancel`, AnalysisJobSchema, { method: 'POST' })
    if (!res.ok) return res.message
    live.set(res.data)
  }

  const activityPart = (
    <Section id="activity" title={job.terminal ? 'How we found it' : 'What happens now'}>
      <ActivityView
        runs={activity.runs}
        terminal={job.terminal}
        meta={
          <>
            <JobBadge status={job.status} compact />
            <span>{STATUS_SENTENCE[job.status]}</span>
            <span>
              <span className="font-mono">{shortSha(job.commit_sha)}</span>
              {job.branch_name ? ` of ${job.branch_name}` : ''}, asked for <Time at={job.created_at} />
              {job.attempts > 1 ? `, attempt ${job.attempts}` : ''}
            </span>
            {job.cancel_requested && !job.terminal ? <span>cancel requested…</span> : null}
          </>
        }
        actions={
          !job.terminal ? (
            <ConfirmAction
              strength="ask"
              title="Cancel this analysis?"
              consequences={<p>What was found so far is thrown away. You can analyze the commit again at any time.</p>}
              cancel="Let it go on"
              confirm="Cancel analysis"
              working="Cancelling…"
              onConfirm={cancel}
            >
              <Button variant="outline" size="sm" disabled={job.cancel_requested}>
                {job.cancel_requested ? 'Cancelling…' : 'Cancel…'}
              </Button>
            </ConfirmAction>
          ) : null
        }
      />
    </Section>
  )

  return (
    <div className="space-y-8">
      {/* stays in one place, so that screen readers hear every change of it */}
      <p role="status" className="sr-only">
        {STATUS_SENTENCE[job.status]}
      </p>
      {failure ? <ErrorState failure={failure} /> : null}

      {job.error_message ? (
        <div role="alert" className="space-y-1.5 rounded-xl border border-destructive/50 p-4">
          <p className="max-w-prose">{job.error_message}</p>
          <p className="flex flex-wrap items-baseline gap-x-4 gap-y-1 text-sm">
            <WhatToDo code={job.error_code} />
            <code className="font-mono text-xs text-muted-foreground">{job.error_code}</code>
          </p>
        </div>
      ) : null}

      {/* while it runs, the work; once it ended, what it means for the reader comes first */}
      {job.terminal ? null : activityPart}

      {job.status === 'BLOCKED' ? <AnswersForm job={job} basePath={basePath} /> : null}

      {job.status === 'SUCCESS' || (job.status === 'BLOCKED' && job.report) ? (
        <ArchitectHandoff
          analysisId={job.id}
          projectId={projectId}
          existingHref={architectureHref}
          home={home}
          allowBlocked={job.status === 'BLOCKED'}
        />
      ) : null}

      {/* these did not stop anything: we went on with an assumption that can be changed */}
      {job.status === 'SUCCESS' ? <AnswersForm job={job} basePath={basePath} /> : null}

      {job.terminal ? <GivenAnswers job={job} basePath={basePath} /> : null}

      {/* the other warnings stand in the report, where they belong */}
      {job.warnings
        .filter((warning) => warning.code === 'AI_RUNS_USED_UP')
        .map((warning) => (
          <Notice key={warning.code} title="Made without AI">
            {warning.message}
          </Notice>
        ))}

      {job.report ? <ReportView report={job.report} code={{ ...repository, sha: job.commit_sha }} /> : null}
      {job.report && job.terminal ? <CodeProposalSection analysisId={job.id} /> : null}

      {job.terminal ? activityPart : null}
    </div>
  )
}
