'use client'

import { useState, useTransition } from 'react'

import { Field } from '@/components/app/field'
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
import { Textarea } from '@/components/ui/textarea'
import { act } from '~/lib/act'

/** Look at the pages of a customer who allowed it. The address works once, so nothing opens it before the person does. */
export function Visit({ teamId, name }: { teamId: string; name: string }) {
  const [open, setOpen] = useState(false)
  const [problem, setProblem] = useState<string>()
  const [url, setUrl] = useState<string>()
  const [busy, start] = useTransition()

  function change(next: boolean) {
    setOpen(next)
    setUrl(undefined)
    setProblem(undefined)
  }

  return (
    <Dialog open={open} onOpenChange={change}>
      <DialogTrigger asChild>
        <Button variant="outline" size="sm">
          Look at their pages
        </Button>
      </DialogTrigger>
      <DialogContent className="sm:max-w-md">
        <form
          className="grid gap-4"
          onSubmit={(event) => {
            event.preventDefault()
            const reason = String(new FormData(event.currentTarget).get('reason')).trim()
            setProblem(undefined)
            start(async () => {
              const answer = await act<{ url: string }>('POST', `/customers/${teamId}/visit`, { reason })
              if (answer.ok) setUrl(answer.data.url)
              else setProblem(answer.message)
            })
          }}
        >
          <DialogHeader>
            <DialogTitle>Look at the pages of {name}</DialogTitle>
            <DialogDescription>
              For half an hour, without a way to change anything. The owner who allowed it gets an e-mail with your name and what
              you write here.
            </DialogDescription>
          </DialogHeader>
          {url ? (
            <p className="text-sm">The door opens once, within a minute.</p>
          ) : (
            <Field label="Why" hint="The customer reads this." error={problem}>
              {(control) => (
                <Textarea
                  {...control}
                  name="reason"
                  required
                  minLength={5}
                  maxLength={300}
                  rows={3}
                  placeholder="Ticket number, or what they asked"
                />
              )}
            </Field>
          )}
          <DialogFooter>
            {url ? (
              <Button asChild>
                <a href={url} target="_blank" rel="noopener noreferrer" onClick={() => change(false)}>
                  Open their pages
                </a>
              </Button>
            ) : (
              <Button type="submit" disabled={busy}>
                {busy ? 'One moment…' : 'Go on'}
              </Button>
            )}
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
