'use client'

import { useRouter } from 'next/navigation'
import { useState, useTransition } from 'react'
import { toast } from 'sonner'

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
import { Label } from '@/components/ui/label'
import { act } from '~/lib/act'

type Extra = Record<string, string | number | boolean | string[] | null>

/**
 * A button that asks why before it does something. The reason is kept in our log, and in the
 * customer's when a customer is touched.
 */
export function Action({
  label,
  title,
  explain,
  path,
  method = 'POST',
  body = {},
  fields,
  numbers = [],
  lists = [],
  seenBy = 'staff',
  tone = 'outline',
  done = 'Done.'
}: {
  label: string
  title: string
  explain: string
  path: string
  method?: 'POST' | 'PUT'
  body?: Extra
  /** more inputs; what they are called is what they are called in the request */
  fields?: React.ReactNode
  /** which of them are numbers, and which hold several values */
  numbers?: string[]
  lists?: string[]
  seenBy?: 'staff' | 'customer'
  tone?: 'outline' | 'destructive' | 'default'
  done?: string
}) {
  const router = useRouter()
  const [open, setOpen] = useState(false)
  const [problem, setProblem] = useState<string | null>(null)
  const [busy, start] = useTransition()

  function submit(form: FormData) {
    setProblem(null)
    start(async () => {
      const typed = [...form].map(([name, raw]) => {
        const text = String(raw).trim()
        if (numbers.includes(name)) return [name, Number(text)]
        if (lists.includes(name)) return [name, text.split(/[\s,]+/).filter(Boolean)]
        return [name, text]
      })
      const result = await act<{ done?: boolean } | null>(method, path, { ...body, ...Object.fromEntries(typed) })
      if (!result.ok) {
        setProblem(result.message)
        return
      }
      setOpen(false)
      toast.success(result.data?.done === false ? 'Asked. It waits for a second person.' : done)
      router.refresh()
    })
  }

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button variant={tone} size="sm">
          {label}
        </Button>
      </DialogTrigger>
      <DialogContent className="sm:max-w-md">
        <form action={submit} className="grid gap-4">
          <DialogHeader>
            <DialogTitle>{title}</DialogTitle>
            <DialogDescription>{explain}</DialogDescription>
          </DialogHeader>
          {fields}
          <div className="grid gap-1.5">
            <Label htmlFor="reason">Why</Label>
            <textarea
              id="reason"
              name="reason"
              required
              minLength={5}
              maxLength={300}
              rows={3}
              className="rounded-lg border border-input bg-transparent px-3 py-2 text-sm outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50"
              placeholder="Ticket number, or what happened"
            />
            <p className="text-xs text-muted-foreground">
              {seenBy === 'customer' ? 'The customer can read this in their log.' : 'Kept in the log of the staff.'}
            </p>
          </div>
          {problem ? (
            <p role="alert" className="text-sm text-destructive">
              {problem}
            </p>
          ) : null}
          <DialogFooter>
            <Button type="submit" variant={tone === 'outline' ? 'default' : tone} disabled={busy}>
              {busy ? 'One moment…' : label}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

/** Agree or not to what somebody else asked for. */
export function Decide({ changeId }: { changeId: string }) {
  const router = useRouter()
  const [busy, start] = useTransition()
  const decide = (agree: boolean) =>
    start(async () => {
      const result = await act('POST', `/changes/${changeId}/decision`, { agree })
      if (result.ok) toast.success(agree ? 'Agreed. It is done.' : 'Refused.')
      else toast.error(result.message)
      router.refresh()
    })
  return (
    <div className="flex gap-2">
      <Button size="sm" disabled={busy} onClick={() => decide(true)}>
        Agree
      </Button>
      <Button size="sm" variant="outline" disabled={busy} onClick={() => decide(false)}>
        Refuse
      </Button>
    </div>
  )
}
