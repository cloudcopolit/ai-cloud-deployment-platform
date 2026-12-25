'use client'

import { useState } from 'react'
import { AlertDialog } from 'radix-ui'

import { Field } from '@/components/app/field'
import { Written } from '@/components/app/written'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { useText } from '#text'

type Strength =
  /** can be undone with some work */
  | { strength: 'ask' }
  /** somebody will read later why */
  | { strength: 'reason'; reasonLabel: string }
  /** cannot be undone: the person types the name */
  | { strength: 'type'; phrase: string }

type Props = Strength & {
  title: string
  /** what happens, to whom, and whether it can be undone */
  consequences: React.ReactNode
  confirm: string
  /** the way back; "Keep it" when something would be deleted */
  cancel?: string
  /** what the button says while it works */
  working: string
  /** the message to show, or nothing when it worked */
  onConfirm: (reason: string) => Promise<string | void>
  /** the button that opens the question */
  children: React.ReactNode
}

/** The only way to ask before something that hurts. The first focus is on the way back. */
export function ConfirmAction(props: Props) {
  const t = useText()
  const { title, consequences, confirm, cancel = t('Keep it'), working, onConfirm, children } = props
  const [open, setOpen] = useState(false)
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string>()
  const [tried, setTried] = useState(false)

  const missing =
    props.strength === 'type' && text.trim() !== props.phrase
      ? t('Type {phrase} exactly as it is written.', { phrase: props.phrase })
      : props.strength === 'reason' && text.trim().length < 3
        ? t('Write a reason. It is stored with your name.')
        : undefined

  function change(next: boolean) {
    if (busy) return
    setOpen(next)
    setText('')
    setTried(false)
    setError(undefined)
  }

  async function go() {
    setTried(true)
    if (missing) return
    setBusy(true)
    setError(undefined)
    const problem = await onConfirm(text.trim())
    setBusy(false)
    if (problem) setError(problem)
    else setOpen(false)
  }

  return (
    <AlertDialog.Root open={open} onOpenChange={change}>
      <AlertDialog.Trigger asChild>{children}</AlertDialog.Trigger>
      <AlertDialog.Portal>
        <AlertDialog.Overlay className="fixed inset-0 z-50 bg-black/40 data-open:animate-in data-open:fade-in-0" />
        <AlertDialog.Content className="fixed top-1/2 left-1/2 z-50 grid max-h-[calc(100svh-2rem)] w-[calc(100%-2rem)] max-w-md -translate-x-1/2 -translate-y-1/2 gap-4 overflow-y-auto rounded-xl border bg-popover p-5 text-sm shadow-xl data-open:animate-in data-open:fade-in-0">
          <div className="space-y-2">
            <AlertDialog.Title className="text-base font-semibold">{title}</AlertDialog.Title>
            <AlertDialog.Description asChild>
              <div className="space-y-2 text-muted-foreground">{consequences}</div>
            </AlertDialog.Description>
          </div>
          {props.strength === 'ask' ? null : (
            <Field
              label={props.strength === 'type' ? t('Type {phrase} to go on', { phrase: props.phrase }) : props.reasonLabel}
              error={tried ? missing : undefined}
            >
              {(control) =>
                props.strength === 'type' ? (
                  <Input
                    {...control}
                    value={text}
                    onChange={(event) => setText(event.target.value)}
                    autoComplete="off"
                    spellCheck={false}
                    className="font-mono"
                  />
                ) : (
                  <Textarea {...control} value={text} onChange={(event) => setText(event.target.value)} maxLength={500} />
                )
              }
            </Field>
          )}
          {error ? (
            <div role="alert">
              <Written as="p" text={t.known(error)} className="text-destructive" />
            </div>
          ) : null}
          <div className="flex flex-wrap justify-end gap-2">
            <AlertDialog.Cancel asChild>
              <Button variant="outline" disabled={busy}>
                {cancel}
              </Button>
            </AlertDialog.Cancel>
            <Button variant="destructive" disabled={busy} onClick={() => void go()}>
              {busy ? working : confirm}
            </Button>
          </div>
        </AlertDialog.Content>
      </AlertDialog.Portal>
    </AlertDialog.Root>
  )
}
