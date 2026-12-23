import { useState } from 'react'
import { Check } from 'lucide-react'

import { Field } from '@/components/app/field'
import { Section } from '@/components/app/section'
import { ErrorState } from '@/components/app/states'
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
import { BillingSchema, type Billing, type PlanOffer } from '@/lib/api/schemas'
import { formatMoney, isFree, planParts } from '@/lib/billing'
import { useChange } from './use-change'

/** The last question before a price counts: what it means, and who the invoice is for. */
function Choose({ teamId, billing, offer }: { teamId: string; billing: Billing; offer: PlanOffer }) {
  const { busy, failure, change } = useChange()
  const [open, setOpen] = useState(false)
  const [name, setName] = useState('')
  const [missing, setMissing] = useState(false)
  const free = isFree(offer)
  const asks = !free && !billing.details.name

  async function choose() {
    if (asks && !name.trim()) return setMissing(true)
    if (asks) {
      const details = { ...billing.details, name: name.trim() }
      if (!(await change('PUT', `/teams/${teamId}/billing/details`, BillingSchema, details))) return
    }
    const body = { price_version_id: offer.price_version_id }
    if (await change('PUT', `/teams/${teamId}/plan`, BillingSchema, body)) setOpen(false)
  }

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button variant="outline" className="w-full">
          Choose {offer.name}
        </Button>
      </DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Change to {offer.name}?</DialogTitle>
          <DialogDescription asChild>
            <div className="space-y-2">
              {free ? (
                <p>From today on nothing is charged. The days until today are on the invoice of this month.</p>
              ) : (
                <>
                  <p>
                    It counts from today, by the day. The invoice comes at the beginning of next month, and you have 14 days to
                    pay it. You can change the plan at any time.
                  </p>
                  {offer.a_month_like_today != null ? (
                    <p className="font-medium text-foreground">
                      With what runs now, a whole month comes to about {formatMoney(offer.a_month_like_today, offer.currency)},
                      without taxes and without what you pay to AWS.
                    </p>
                  ) : null}
                </>
              )}
              <p>Nothing that runs is stopped by a plan.</p>
            </div>
          </DialogDescription>
        </DialogHeader>
        {asks ? (
          <Field
            label="Who are the invoices for?"
            hint="A company or a person. You can add an address and a tax number later."
            error={missing && !name.trim() ? 'An invoice needs a name.' : undefined}
          >
            {(control) => (
              <Input
                {...control}
                value={name}
                onChange={(event) => setName(event.target.value)}
                maxLength={200}
                autoComplete="organization"
              />
            )}
          </Field>
        ) : null}
        {failure ? <ErrorState failure={failure} /> : null}
        <DialogFooter>
          <Button variant="outline" onClick={() => setOpen(false)} disabled={busy}>
            Stay with {billing.plan_name ?? 'the plan you have'}
          </Button>
          <Button onClick={() => void choose()} disabled={busy}>
            {busy ? 'Changing…' : `Change to ${offer.name}`}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

/** The plans beside each other, part by part, with the same parts in the same places. */
export function BillingPlans({ teamId, billing }: { teamId: string; billing: Billing }) {
  return (
    <Section id="plans" title="Plan" aside="Prices for a month, without taxes. You pay AWS yourself.">
      <ul className="grid gap-4 lg:grid-cols-3">
        {billing.plans.map((offer) => (
          <li
            key={offer.price_version_id}
            className={`flex flex-col gap-4 rounded-xl border p-4 ${offer.current ? 'border-primary bg-card' : 'bg-card'}`}
          >
            <div className="flex min-h-10 items-start justify-between gap-3">
              <h3 className="text-base font-semibold">{offer.name}</h3>
              {offer.a_month_like_today != null ? (
                <p className="text-end text-sm">
                  <span className="font-medium tabular-nums">{formatMoney(offer.a_month_like_today, offer.currency)}</span>
                  <span className="block text-xs text-muted-foreground">a month, as you use it now</span>
                </p>
              ) : isFree(offer) ? (
                <p className="text-sm font-medium">Free</p>
              ) : null}
            </div>
            <dl className="flex-1 space-y-2.5 text-sm">
              {planParts(offer).map((part) => (
                <div key={part.name}>
                  <dt className="text-xs text-muted-foreground">{part.name}</dt>
                  <dd>{part.text}</dd>
                </div>
              ))}
            </dl>
            {offer.current ? (
              <p className="flex h-9 items-center justify-center gap-1.5 text-sm font-medium">
                <Check className="size-4 text-success" aria-hidden /> Your plan
              </p>
            ) : billing.may_change ? (
              <Choose teamId={teamId} billing={billing} offer={offer} />
            ) : null}
          </li>
        ))}
      </ul>
    </Section>
  )
}
