'use client'

import { useRouter } from 'next/navigation'
import { useState, useTransition } from 'react'

import { CheckboxField, Field } from '@/components/app/field'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { Textarea } from '@/components/ui/textarea'
import { act } from '~/lib/act'
import type { Schemas } from '~/lib/api'

function Form({
  label,
  title,
  explain,
  confirm,
  tone = 'outline',
  send,
  children
}: {
  label: string
  title: string
  explain: string
  confirm: string
  tone?: 'outline' | 'default'
  send: (form: FormData) => Promise<{ ok: boolean; message?: string }>
  children: React.ReactNode
}) {
  const router = useRouter()
  const [open, setOpen] = useState(false)
  const [problem, setProblem] = useState<string>()
  const [busy, start] = useTransition()

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button variant={tone} size="sm">
          {label}
        </Button>
      </DialogTrigger>
      <DialogContent className="sm:max-w-lg">
        <form
          className="grid gap-4"
          onSubmit={(event) => {
            event.preventDefault()
            const form = new FormData(event.currentTarget)
            setProblem(undefined)
            start(async () => {
              const answer = await send(form)
              if (!answer.ok) return setProblem(answer.message)
              setOpen(false)
              router.refresh()
            })
          }}
        >
          <DialogHeader>
            <DialogTitle>{title}</DialogTitle>
            <DialogDescription>{explain}</DialogDescription>
          </DialogHeader>
          {children}
          {problem ? (
            <p role="alert" className="text-sm text-destructive">
              {problem}
            </p>
          ) : null}
          <DialogFooter>
            <Button type="submit" disabled={busy}>
              {busy ? 'One moment…' : confirm}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

const said = (form: FormData, name: string) => String(form.get(name) ?? '').trim()

/** The time somebody typed is in their own zone. */
const moment = (text: string) => (text ? new Date(text).toISOString() : null)

export function Announce({ parts }: { parts: Schemas['PartName'][] }) {
  const [kind, setKind] = useState<'INCIDENT' | 'MAINTENANCE'>('INCIDENT')
  return (
    <Form
      label="Announce"
      title="Tell all customers"
      explain="It is on the status page at once, and on top of every customer’s pages while it goes on. Everybody can read it."
      confirm="Announce it"
      tone="default"
      send={(form) =>
        act('POST', '/announcements', {
          kind,
          title: said(form, 'title'),
          text: said(form, 'text'),
          parts: form.getAll('parts').map(String),
          starts_at: moment(said(form, 'starts_at')),
          ends_at: moment(said(form, 'ends_at'))
        })
      }
    >
      <Field label="What it is">
        {(control) => (
          <Select {...control} value={kind} onChange={(event) => setKind(event.target.value as typeof kind)}>
            <option value="INCIDENT">Something is wrong now</option>
            <option value="MAINTENANCE">Maintenance we plan</option>
          </Select>
        )}
      </Field>
      <Field label="Title">
        {(control) => (
          <Input {...control} name="title" required minLength={5} maxLength={120} placeholder="Deployments start late" />
        )}
      </Field>
      {kind === 'MAINTENANCE' ? (
        <div className="grid grid-cols-2 gap-3">
          <Field label="From">{(control) => <Input {...control} name="starts_at" type="datetime-local" required />}</Field>
          <Field label="Until">{(control) => <Input {...control} name="ends_at" type="datetime-local" required />}</Field>
        </div>
      ) : null}
      <fieldset>
        <legend className="mb-1.5 text-sm font-medium">Parts it touches</legend>
        <div className="grid gap-1.5 sm:grid-cols-2">
          {parts.map((part) => (
            <CheckboxField key={part.key} name="parts" value={part.key}>
              {part.name}
            </CheckboxField>
          ))}
        </div>
      </fieldset>
      <Field
        label="What customers read"
        hint="What they notice, what we do, and what they can do meanwhile. No names of customers."
      >
        {(control) => <Textarea {...control} name="text" required minLength={5} maxLength={1000} rows={4} />}
      </Field>
    </Form>
  )
}

export function SayMore({ id, title }: { id: string; title: string }) {
  return (
    <Form
      label="Say more"
      title={title}
      explain="Customers read the newest entry first. What was said before stays."
      confirm="Say it"
      send={(form) => act('POST', `/announcements/${id}/say`, { text: said(form, 'text'), over: form.get('over') === 'on' })}
    >
      <Field label="What is new">
        {(control) => <Textarea {...control} name="text" required minLength={5} maxLength={1000} rows={4} />}
      </Field>
      <CheckboxField name="over">It is over</CheckboxField>
    </Form>
  )
}
