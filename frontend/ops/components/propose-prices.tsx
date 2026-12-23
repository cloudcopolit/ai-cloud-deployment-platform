'use client'

import { useRouter } from 'next/navigation'
import { useState, useTransition } from 'react'
import { toast } from 'sonner'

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
import { Input } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { Textarea } from '@/components/ui/textarea'
import type { Schemas } from '~/lib/api'
import { act } from '~/lib/act'
import { stepsFrom, stepsText } from '~/lib/prices'

type Version = Schemas['PriceVersionRead']

const NUMBERS = [
  ['project', 'A project, a month'],
  ['environment', 'An environment beyond those'],
  ['server', 'A server'],
  ['ai_run', 'An analysis with AI beyond those'],
  ['environments_included', 'Environments in a project'],
  ['projects_at_least', 'Projects paid at least'],
  ['ai_runs_included', 'Analyses with AI in a project']
] as const

/** New prices, starting from those that are sold now. A second person has to agree. */
export function ProposePrices({ live }: { live: Version[] }) {
  const router = useRouter()
  const [open, setOpen] = useState(false)
  const [from, setFrom] = useState(live[0]?.id ?? '')
  const [problem, setProblem] = useState<string | null>(null)
  const [busy, start] = useTransition()
  const base = live.find((version) => version.id === from)
  if (!base) return null

  function submit(form: FormData) {
    const text = (name: string) => String(form.get(name) ?? '').trim()
    const steps = stepsFrom(text('aws_share'))
    if (!steps) return setProblem('Write the share like this: 10% to 1000, 7% to 10000, 5%')
    setProblem(null)
    start(async () => {
      const result = await act('POST', '/prices', {
        plan: base!.plan,
        currency: text('currency').toUpperCase(),
        reason: text('reason'),
        prices: {
          ...Object.fromEntries(NUMBERS.map(([name]) => [name, Number(text(name))])),
          aws_share: steps,
          aws_share_limit: text('aws_share_limit') ? Number(text('aws_share_limit')) : null,
          usd_rate: Number(text('usd_rate'))
        }
      })
      if (!result.ok) return setProblem(result.message)
      setOpen(false)
      toast.success('Asked. The prices wait for a second person.')
      router.refresh()
    })
  }

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button size="sm">New prices…</Button>
      </DialogTrigger>
      <DialogContent className="sm:max-w-xl">
        {/* another plan to start from is another form, with its own numbers */}
        <form key={base.id} action={submit} className="grid gap-4">
          <DialogHeader>
            <DialogTitle>New prices</DialogTitle>
            <DialogDescription>Teams that have the plan keep what they pay. A second person has to agree.</DialogDescription>
          </DialogHeader>
          <Field label="Plan" hint="The fields start with what is sold now.">
            {(control) => (
              <Select {...control} value={from} onChange={(event) => setFrom(event.target.value)}>
                {live.map((version) => (
                  <option key={version.id} value={version.id}>
                    {version.plan_name}, {version.currency}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Currency">
              {(control) => (
                <Input {...control} name="currency" required pattern="[A-Za-z]{3}" maxLength={3} defaultValue={base.currency} />
              )}
            </Field>
            <Field label="A dollar at AWS in it">
              {(control) => (
                <Input {...control} name="usd_rate" type="number" step="any" min="0.0001" required defaultValue={base.usd_rate} />
              )}
            </Field>
            {NUMBERS.map(([name, label]) => (
              <Field key={name} label={label}>
                {(control) => (
                  <Input {...control} name={name} type="number" step="any" min={0} required defaultValue={base.prices[name]} />
                )}
              </Field>
            ))}
            <Field label="Share of AWS at most, an environment" optional>
              {(control) => (
                <Input
                  {...control}
                  name="aws_share_limit"
                  type="number"
                  step="any"
                  min="0.01"
                  defaultValue={base.prices.aws_share_limit ?? ''}
                />
              )}
            </Field>
          </div>
          <Field label="Share of what AWS costs" hint="In dollars a month: 10% to 1000, 7% to 10000, 5%">
            {(control) => <Input {...control} name="aws_share" required defaultValue={stepsText(base.prices.aws_share)} />}
          </Field>
          <Field label="Why" hint="Kept in the log of the staff." error={problem ?? undefined}>
            {(control) => <Textarea {...control} name="reason" required minLength={5} maxLength={300} rows={2} />}
          </Field>
          <DialogFooter>
            <Button type="submit" disabled={busy}>
              {busy ? 'One moment…' : 'Ask a second person'}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
