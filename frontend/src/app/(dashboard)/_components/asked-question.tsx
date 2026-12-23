import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { useState } from 'react'
import { ArrowRight, Check, Loader2, X } from 'lucide-react'

import { Money } from '@/components/app/money'
import { ErrorState } from '@/components/app/states'
import { Button } from '@/components/ui/button'
import { apiFetch } from '@/lib/api/client'
import type { ApiFailure } from '@/lib/api/result'
import { SuggestionUsedSchema, type AskedQuestion, type Suggestion } from '@/lib/api/schemas'
import { blocksOf, CERTAINTY, partsOf } from '@/lib/assistant'
import { shortSha } from '@/lib/format'

function Line({ text }: { text: string }) {
  return partsOf(text).map((part, i) =>
    part.code ? (
      <code key={i} className="rounded-sm bg-muted px-1 font-mono text-[0.92em] break-words">
        {part.text}
      </code>
    ) : (
      part.text
    )
  )
}

function Text({ text }: { text: string }) {
  return (
    <div dir="auto" className="space-y-2 break-words">
      {blocksOf(text).map((block, i) =>
        block.kind === 'text' ? (
          <p key={i}>
            <Line text={block.text} />
          </p>
        ) : (
          <ul key={i} className="list-disc space-y-1 ps-5">
            {block.items.map((item, j) => (
              <li key={j}>
                <Line text={item} />
              </li>
            ))}
          </ul>
        )
      )}
    </div>
  )
}

/** What was looked at, in order. The ones that the answer rests on have a tick. */
function Steps({ question }: { question: AskedQuestion }) {
  const because = question.answer?.because ?? []
  const working = question.status !== 'DONE' && question.status !== 'FAILED'
  return (
    <ol className="space-y-1 text-sm text-muted-foreground" aria-label="What it looked at">
      {question.steps.map((step) => (
        <li key={step.number} className="flex items-start gap-2">
          {step.failed ? (
            <X className="mt-0.5 size-4 shrink-0 text-destructive" aria-label="Did not work:" />
          ) : because.includes(step.number) ? (
            <Check className="mt-0.5 size-4 shrink-0 text-success" aria-label="The answer rests on this:" />
          ) : (
            <span aria-hidden className="mx-1.5 mt-2 size-1 shrink-0 rounded-full bg-border-strong" />
          )}
          <span className="min-w-0 break-words">{step.text}</span>
        </li>
      ))}
      {working ? (
        <li className="flex items-center gap-2">
          <Loader2 className="size-4 shrink-0 animate-spin" aria-hidden />
          {question.status === 'LOOKING' ? 'Looking…' : 'Thinking…'}
        </li>
      ) : null}
    </ol>
  )
}

const TITLE: Record<Suggestion['kind'], string> = {
  settings: 'Change the settings',
  go_back: 'Go back to an earlier release',
  deploy_again: 'Deploy the same release again'
}

function SuggestionCard({ question, suggestion: s }: { question: AskedQuestion; suggestion: Suggestion }) {
  const router = useRouter()
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<ApiFailure | null>(null)
  const [made, setMade] = useState(s.used_deployment_id)

  async function use() {
    setBusy(true)
    setFailure(null)
    const answer = await apiFetch(`/assistant/questions/${question.id}/plan`, SuggestionUsedSchema, { method: 'POST' })
    setBusy(false)
    if (!answer.ok) return setFailure(answer)
    setMade(answer.data.deployment_id)
    router.push(`/projects/${answer.data.project_id}/deployments/${answer.data.deployment_id}`)
  }

  return (
    <div className="space-y-3 rounded-xl border p-4">
      <div className="space-y-1">
        <h3 className="font-medium">{TITLE[s.kind]}</h3>
        <p dir="auto" className="text-sm text-muted-foreground">
          {s.why}
        </p>
      </div>
      {s.changes.length || s.commit_sha ? (
        <dl className="space-y-1.5 text-sm">
          {s.changes.map((change) => (
            <div key={`${change.service}-${change.setting}`} className="flex flex-wrap justify-between gap-x-4">
              <dt className="text-muted-foreground">
                {change.setting}
                {change.service ? ` (${change.service})` : ''}
              </dt>
              <dd className="inline-flex items-center gap-1.5 tabular-nums">
                {change.before}
                <ArrowRight className="size-3.5 text-muted-foreground rtl:rotate-180" aria-label="becomes" />
                <span className="font-medium">{change.after}</span>
              </dd>
            </div>
          ))}
          {s.commit_sha ? (
            <div className="flex justify-between gap-4">
              <dt className="text-muted-foreground">Commit</dt>
              <dd className="font-mono">{shortSha(s.commit_sha)}</dd>
            </div>
          ) : null}
          {typeof s.monthly_before === 'number' && typeof s.monthly_after === 'number' ? (
            <div className="flex flex-wrap justify-between gap-x-4 border-t pt-1.5">
              <dt className="text-muted-foreground">Price a month</dt>
              <dd className="inline-flex items-center gap-1.5">
                <Money usd={s.monthly_before} />
                <ArrowRight className="size-3.5 text-muted-foreground rtl:rotate-180" aria-label="becomes" />
                <span className="font-medium">
                  <Money usd={s.monthly_after} />
                </span>
              </dd>
            </div>
          ) : null}
        </dl>
      ) : null}
      {failure ? <ErrorState failure={failure} /> : null}
      {made ? (
        <p className="text-sm">A plan was made from this.</p>
      ) : s.not_possible ? (
        <p className="text-sm">{s.not_possible}</p>
      ) : (
        <div className="space-y-2">
          <Button onClick={() => void use()} disabled={busy}>
            {busy ? 'Making the plan…' : 'Make the plan'}
          </Button>
          <p className="text-xs text-muted-foreground">Nothing that runs changes before somebody approves it.</p>
        </div>
      )}
    </div>
  )
}

/** One question, what was looked at, and the answer. */
export function Asked({ question }: { question: AskedQuestion }) {
  const { answer } = question
  return (
    <article className="space-y-3">
      <header>
        <h3 dir="auto" className="font-medium break-words">
          {question.question}
        </h3>
        <p className="text-xs text-muted-foreground">About {question.about}</p>
      </header>
      <Steps question={question} />
      <div aria-live="polite" className="space-y-3">
        {question.error_message ? <p className="text-sm text-destructive">{question.error_message}</p> : null}
        {answer ? (
          <>
            <Text text={answer.text} />
            <p className="text-xs text-muted-foreground">
              {answer.by_rules ? 'Written by rules, not by a language model.' : CERTAINTY[answer.certainty]}
            </p>
            {answer.pages.length ? (
              <ul className="space-y-1 text-sm" aria-label="In the guide">
                {answer.pages.map((page) => (
                  <li key={`${page.page}#${page.anchor}`}>
                    <Link
                      href={`/guide/${page.page}#${page.anchor}`}
                      target="_blank"
                      className="inline-flex min-h-6 items-center underline underline-offset-4"
                    >
                      Guide: {page.title}
                    </Link>
                  </li>
                ))}
              </ul>
            ) : null}
            {answer.suggestion ? <SuggestionCard question={question} suggestion={answer.suggestion} /> : null}
          </>
        ) : null}
      </div>
    </article>
  )
}
