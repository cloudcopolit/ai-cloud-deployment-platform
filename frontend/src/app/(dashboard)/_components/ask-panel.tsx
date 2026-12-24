'use client'

import Link from '@/components/app/link'
import { useEffect, useRef, useState } from 'react'
import { X } from 'lucide-react'

import { ConfirmAction } from '@/components/app/confirm-action'
import { ErrorState } from '@/components/app/states'
import { Button } from '@/components/ui/button'
import { Textarea } from '@/components/ui/textarea'
import { examplesFor, type Subject } from '@/lib/assistant'
import { may } from '@/lib/permissions'
import { useText } from '#text'
import { Asked } from './asked-question'
import { useQuestions } from './use-questions'

/** A keyboard one can see all the time: Enter asks there, and the field takes the focus. */
const hasKeyboard = () => window.matchMedia('(pointer: fine)').matches

/** What to know before the first question. */
function Start({ subject, onAsk }: { subject: Subject; onAsk: (question: string) => void }) {
  const t = useText()
  return (
    <div className="space-y-5 text-sm">
      <p className="text-muted-foreground">
        {t(
          'It reads what you can see here and the guide, and says what it looked at. It changes nothing: a suggestion becomes a plan that somebody has to approve.'
        )}
      </p>
      <ul className="space-y-2">
        {examplesFor(subject).map((example) => (
          <li key={example}>
            <Button
              variant="outline"
              className="h-auto min-h-9 justify-start text-start whitespace-normal"
              onClick={() => onAsk(t(example))}
            >
              {t(example)}
            </Button>
          </li>
        ))}
      </ul>
      <p className="text-xs text-muted-foreground">
        {t(
          'Your question and what it looks at go to a language model. Only you see the conversation, and it is deleted after 30 days.'
        )}
      </p>
    </div>
  )
}

function TurnedOff({ subject }: { subject: Subject }) {
  const t = useText()
  return (
    <div className="space-y-3 text-sm">
      <p className="font-medium">{t('The assistant is off for {team}.', { team: subject.team.name })}</p>
      <p className="text-muted-foreground">
        {may(subject.team, 'members')
          ? t(
              'It answers questions about your applications from what you can see yourself. You decide whether your team uses it.'
            )
          : t('An admin or owner of the team can turn it on.')}
      </p>
      {may(subject.team, 'members') ? (
        <Button asChild>
          <Link href={`/team/${subject.team.id}?tab=assistant`}>{t('See what it does')}</Link>
        </Button>
      ) : null}
    </div>
  )
}

export function AskPanel({
  subject,
  wanted,
  onTaken,
  onClose
}: {
  subject: Subject
  /** a question that a page asks for somebody */
  wanted: string | null
  onTaken: () => void
  onClose: () => void
}) {
  const t = useText()
  const { thread, failure, busy, send, forget } = useQuestions()
  const [text, setText] = useState('')
  const field = useRef<HTMLTextAreaElement>(null)
  const end = useRef<HTMLDivElement>(null)
  const on = subject.team.assistant

  useEffect(() => {
    if (hasKeyboard()) field.current?.focus()
  }, [])
  const length = JSON.stringify(thread).length
  useEffect(() => {
    if (length > 2) end.current?.scrollIntoView({ block: 'nearest' })
  }, [length])

  async function submit(question = text) {
    if (busy || question.trim().length < 2) return
    if (await send(question.trim(), subject)) setText('')
    if (hasKeyboard()) field.current?.focus()
  }

  // once for every wish of a page; what is still being answered gives way to it
  const taken = useRef<string | null>(null)
  useEffect(() => {
    if (wanted === taken.current) return
    taken.current = wanted
    if (!wanted) return
    onTaken()
    if (on) void send(wanted, subject)
    // eslint-disable-next-line react-hooks/exhaustive-deps -- only a new wish starts it
  }, [wanted])

  return (
    <section
      aria-labelledby="ask-title"
      onKeyDown={(event) => {
        if (event.key === 'Escape') onClose()
      }}
      className="fixed inset-y-0 end-0 z-30 flex w-full flex-col border-s bg-background sm:w-[26rem] print:hidden"
    >
      <header className="flex h-14 shrink-0 items-center justify-between gap-2 border-b px-4">
        <h2 id="ask-title" className="font-semibold">
          {t('Ask')}
        </h2>
        <div className="flex items-center gap-1">
          {thread.length ? (
            <ConfirmAction
              strength="ask"
              title={t('Delete this conversation?')}
              consequences={
                <p>{t('Your questions and the answers are deleted. A plan that was made from one of them stays.')}</p>
              }
              cancel={t('Keep it')}
              confirm={t('Delete the conversation')}
              working={t('Deleting…')}
              onConfirm={forget}
            >
              <Button variant="ghost" size="sm">
                {t('Delete…')}
              </Button>
            </ConfirmAction>
          ) : null}
          <Button variant="ghost" size="icon-sm" onClick={onClose}>
            <X aria-hidden />
            <span className="sr-only">{t('Close the assistant')}</span>
          </Button>
        </div>
      </header>

      <div className="flex-1 space-y-8 overflow-y-auto p-4" tabIndex={0} role="region" aria-label={t('Conversation')}>
        {!on ? <TurnedOff subject={subject} /> : null}
        {on && !thread.length && !busy ? <Start subject={subject} onAsk={(question) => void submit(question)} /> : null}
        {thread.map((question) => (
          <Asked key={question.id} question={question} />
        ))}
        {failure ? <ErrorState failure={failure} /> : null}
        <div ref={end} />
      </div>

      {on ? (
        <form
          className="shrink-0 space-y-2 border-t p-4"
          onSubmit={(event) => {
            event.preventDefault()
            void submit()
          }}
        >
          <label htmlFor="ask-text" className="block text-sm">
            {t.rich('About {subject}', { subject: <span className="font-medium">{subject.label}</span> })}
          </label>
          <Textarea
            id="ask-text"
            ref={field}
            dir="auto"
            className="max-h-48"
            maxLength={2000}
            value={text}
            placeholder={t('Your question')}
            onChange={(event) => setText(event.target.value)}
            onKeyDown={(event) => {
              if (event.key !== 'Enter' || event.shiftKey || event.nativeEvent.isComposing || !hasKeyboard()) return
              event.preventDefault()
              void submit()
            }}
          />
          <div className="flex items-center justify-between gap-3">
            <p className="text-xs text-muted-foreground pointer-coarse:sr-only">
              {t('Enter asks, Shift and Enter begins a new line.')}
            </p>
            <Button type="submit" disabled={busy || text.trim().length < 2}>
              {busy ? t('Working…') : t('Ask')}
            </Button>
          </div>
        </form>
      ) : null}
    </section>
  )
}
