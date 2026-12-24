import Link, { useGo } from '@/components/app/link'
import { useState } from 'react'
import { Check, Loader2, X } from 'lucide-react'

import { ErrorState } from '@/components/app/states'
import { Written } from '@/components/app/written'
import { SettingChanges } from '@/components/deployments/setting-changes'
import { Button } from '@/components/ui/button'
import { apiFetch } from '@/lib/api/client'
import type { ApiFailure } from '@/lib/api/result'
import { SuggestionUsedSchema, type AskedQuestion, type Suggestion } from '@/lib/api/schemas'
import { blocksOf, CERTAINTY, partsOf } from '@/lib/assistant'
import type { Plain } from '@/lib/text/say'
import { useText } from '#text'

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
  const t = useText()
  const because = question.answer?.because ?? []
  const working = question.status !== 'DONE' && question.status !== 'FAILED'
  return (
    <ol className="space-y-1 text-sm text-muted-foreground" aria-label={t('What it looked at')}>
      {question.steps.map((step) => (
        <li key={step.number} className="flex items-start gap-2">
          {step.failed ? (
            <X className="mt-0.5 size-4 shrink-0 text-destructive" aria-label={t('Did not work:')} />
          ) : because.includes(step.number) ? (
            <Check className="mt-0.5 size-4 shrink-0 text-success" aria-label={t('The answer rests on this:')} />
          ) : (
            <span aria-hidden className="mx-1.5 mt-2 size-1 shrink-0 rounded-full bg-border-strong" />
          )}
          <Written text={step.text} className="min-w-0 break-words" />
        </li>
      ))}
      {working ? (
        <li className="flex items-center gap-2">
          <Loader2 className="size-4 shrink-0 animate-spin" aria-hidden />
          {question.status === 'LOOKING' ? t('Looking…') : t('Thinking…')}
        </li>
      ) : null}
    </ol>
  )
}

const TITLE: Record<Suggestion['kind'], Plain> = {
  settings: 'Change the settings',
  go_back: 'Go back to an earlier release',
  deploy_again: 'Deploy the same release again'
}

function SuggestionCard({ question, suggestion: s }: { question: AskedQuestion; suggestion: Suggestion }) {
  const go = useGo()
  const [busy, setBusy] = useState(false)
  const t = useText()
  const [failure, setFailure] = useState<ApiFailure | null>(null)
  const [made, setMade] = useState(s.used_deployment_id)

  async function use() {
    setBusy(true)
    setFailure(null)
    const answer = await apiFetch(`/assistant/questions/${question.id}/plan`, SuggestionUsedSchema, { method: 'POST' })
    setBusy(false)
    if (!answer.ok) return setFailure(answer)
    setMade(answer.data.deployment_id)
    go(`/projects/${answer.data.project_id}/deployments/${answer.data.deployment_id}`)
  }

  return (
    <div className="space-y-3 rounded-xl border p-4">
      <div className="space-y-1">
        <h3 className="font-medium">{t(TITLE[s.kind])}</h3>
        <p dir="auto" className="text-sm text-muted-foreground">
          {s.why}
        </p>
      </div>
      <SettingChanges changes={s.changes} commit={s.commit_sha} before={s.monthly_before} after={s.monthly_after} />
      {failure ? <ErrorState failure={failure} /> : null}
      {made ? (
        <p className="text-sm">{t('A plan was made from this.')}</p>
      ) : s.not_possible ? (
        <Written as="p" text={s.not_possible} className="text-sm" />
      ) : (
        <div className="space-y-2">
          <Button onClick={() => void use()} disabled={busy}>
            {busy ? t('Making the plan…') : t('Make the plan')}
          </Button>
          <p className="text-xs text-muted-foreground">{t('Nothing that runs changes before somebody approves it.')}</p>
        </div>
      )}
    </div>
  )
}

/** One question, what was looked at, and the answer. */
export function Asked({ question }: { question: AskedQuestion }) {
  const t = useText()
  const { answer } = question
  return (
    <article className="space-y-3">
      <header>
        <h3 dir="auto" className="font-medium break-words">
          {question.question}
        </h3>
        <p className="text-xs text-muted-foreground">{t('About {subject}', { subject: question.about })}</p>
      </header>
      <Steps question={question} />
      <div aria-live="polite" className="space-y-3">
        {question.error_message ? <Written as="p" text={question.error_message} className="text-sm text-destructive" /> : null}
        {answer ? (
          <>
            <Text text={answer.text} />
            <p className="text-xs text-muted-foreground">
              {answer.by_rules ? t('Written by rules, not by a language model.') : t(CERTAINTY[answer.certainty])}
            </p>
            {answer.pages.length ? (
              <ul className="space-y-1 text-sm" aria-label={t('In the guide')}>
                {answer.pages.map((page) => (
                  <li key={`${page.page}#${page.anchor}`}>
                    <Link
                      href={`/guide/${page.page}#${page.anchor}`}
                      target="_blank"
                      className="inline-flex min-h-6 items-center underline underline-offset-4"
                    >
                      {t('Guide: {page}', { page: page.title })}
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
