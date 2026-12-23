import { useState } from 'react'

import { Field, NumberField, Option } from '@/components/app/field'
import { SaveBar } from '@/components/app/save-bar'
import { Section } from '@/components/app/section'
import { ErrorState } from '@/components/app/states'
import { Time } from '@/components/app/time'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { BillingSchema, CostAccountSchema, type Billing, type BillingDetails, type SpendingLimits } from '@/lib/api/schemas'
import { shortMoney } from '@/lib/billing'
import { useChange } from './use-change'

/** Saves one of the two forms and says what is not saved yet. */
function useForm<T extends object>(
  path: string,
  saved: T,
  pick: (billing: Billing) => T,
  names: Record<keyof T & string, string>
) {
  const { failure, change } = useChange()
  const [value, setValue] = useState(saved)
  const [state, setState] = useState<'editing' | 'saving' | 'saved' | 'failed'>('editing')
  const [known, setKnown] = useState(saved)
  // it was changed in another part of the page: what the person is typing stays
  if (JSON.stringify(known) !== JSON.stringify(saved)) {
    setKnown(saved)
    setValue((old) => {
      const untouched = Object.entries(saved).filter(([key]) => old[key as keyof T] === known[key as keyof T])
      return { ...old, ...Object.fromEntries(untouched) }
    })
  }
  const changed = (Object.keys(names) as (keyof T & string)[]).filter((key) => (value[key] ?? '') !== (saved[key] ?? ''))
  return {
    value,
    failure,
    state,
    changed: changed.map((key) => names[key]),
    set: (part: Partial<T>) => {
      setState('editing')
      setValue((old) => ({ ...old, ...part }))
    },
    discard: () => setValue(saved),
    save: async () => {
      setState('saving')
      const answer = await change('PUT', path, BillingSchema, value)
      setState(answer ? 'saved' : 'failed')
      if (!answer) return
      setKnown(pick(answer))
      setValue(pick(answer))
    }
  }
}

/** The most this team wants to spend: at AWS, and for analyses beyond the plan. */
export function SpendingLimitsForm({ teamId, billing }: { teamId: string; billing: Billing }) {
  const form = useForm<SpendingLimits>(`/teams/${teamId}/billing/limits`, billing.limits, (answer) => answer.limits, {
    budget_usd: 'budget',
    budget_stops: 'what the budget stops',
    extra_ai_runs: 'analyses beyond the plan'
  })
  const { value } = form
  const price = billing.plans.find((offer) => offer.current)?.prices.ai_run
  const disabled = !billing.may_change || form.state === 'saving'
  return (
    <Section id="limits" title="Limits you set">
      <form
        className="space-y-5 rounded-xl border bg-card p-4 sm:p-5"
        onSubmit={(event) => {
          event.preventDefault()
          void form.save()
        }}
      >
        <div className="max-w-md space-y-3">
          <Field
            label="Budget for AWS, in dollars a month"
            optional
            hint="For everything CloudPilot looks after, in all projects. We write to you when the month is on its way to 80 and to 100 percent of it."
          >
            {(control) => (
              <Input
                {...control}
                type="number"
                inputMode="decimal"
                min={1}
                max={1_000_000}
                step="any"
                disabled={disabled}
                value={value.budget_usd ?? ''}
                onChange={(event) => {
                  const budget = event.target.value === '' ? null : event.target.valueAsNumber
                  form.set({ budget_usd: budget, ...(budget === null ? { budget_stops: false } : {}) })
                }}
              />
            )}
          </Field>
          <Option
            title="A plan that goes above the budget cannot be approved"
            text="Off: the budget only warns. Plans that make something cheaper always work, and nothing that runs is stopped."
            checked={value.budget_stops}
            disabled={disabled || value.budget_usd == null}
            onChange={(budget_stops) => form.set({ budget_stops })}
          />
        </div>
        {price ? (
          <div className="max-w-md">
            <NumberField
              label="Analyses with AI beyond the plan, a month"
              hint={`${shortMoney(price)} each, only when you need them. At 0 further analyses go on with rules alone and cost nothing.`}
              value={value.extra_ai_runs}
              min={0}
              max={10_000}
              disabled={disabled}
              onChange={(extra_ai_runs) => form.set({ extra_ai_runs })}
            />
          </div>
        ) : null}
        {form.failure ? <ErrorState failure={form.failure} /> : null}
        <SaveBar changed={form.changed} state={form.state} said="Saved." onDiscard={form.discard} />
      </form>
    </Section>
  )
}

export function BillingDetailsForm({ teamId, billing }: { teamId: string; billing: Billing }) {
  const form = useForm<BillingDetails>(`/teams/${teamId}/billing/details`, billing.details, (answer) => answer.details, {
    name: 'name',
    address: 'address',
    tax_id: 'tax number',
    phone: 'phone number'
  })
  const { value } = form
  const disabled = !billing.may_change || form.state === 'saving'
  return (
    <Section
      id="details"
      title="Who the invoices are for"
      aside="It counts for the next invoice. One that is written stays as it is."
    >
      <form
        className="space-y-4 rounded-xl border bg-card p-4 sm:p-5"
        onSubmit={(event) => {
          event.preventDefault()
          void form.save()
        }}
      >
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Name" hint="A company or a person.">
            {(control) => (
              <Input
                {...control}
                value={value.name ?? ''}
                maxLength={200}
                disabled={disabled}
                autoComplete="organization"
                onChange={(event) => form.set({ name: event.target.value })}
              />
            )}
          </Field>
          <Field label="Tax number" optional>
            {(control) => (
              <Input
                {...control}
                value={value.tax_id ?? ''}
                maxLength={64}
                disabled={disabled}
                autoComplete="off"
                onChange={(event) => form.set({ tax_id: event.target.value })}
              />
            )}
          </Field>
          <Field label="Address" optional>
            {(control) => (
              <Textarea
                {...control}
                value={value.address ?? ''}
                maxLength={500}
                rows={3}
                disabled={disabled}
                autoComplete="street-address"
                onChange={(event) => form.set({ address: event.target.value })}
              />
            )}
          </Field>
          <Field label="Phone number" optional hint="The payment page asks for one. We use it for nothing else.">
            {(control) => (
              <Input
                {...control}
                type="tel"
                value={value.phone ?? ''}
                maxLength={32}
                disabled={disabled}
                autoComplete="tel"
                onChange={(event) => form.set({ phone: event.target.value })}
              />
            )}
          </Field>
        </div>
        {form.failure ? <ErrorState failure={form.failure} /> : null}
        <SaveBar changed={form.changed} state={form.state} said="Saved." onDiscard={form.discard} />
      </form>
    </Section>
  )
}

/** Estimates or real costs, for each AWS account. Reading costs the customer a cent a day. */
export function RealCosts({ billing, mayConnect }: { billing: Billing; mayConnect: boolean }) {
  const { busy, failure, change } = useChange()
  if (!billing.accounts.length) return null
  return (
    <Section id="real-costs" title="What AWS really costs">
      <div className="space-y-4 rounded-xl border bg-card p-4 sm:p-5">
        <p className="max-w-prose text-sm text-muted-foreground">
          These numbers come from the plans, which know the prices of AWS and not your traffic. CloudPilot can read once a day
          what its resources really cost. AWS charges you one cent for each time.
        </p>
        {billing.accounts.map((account) => (
          <div key={account.id} className="space-y-1">
            <Option
              title={`Read the costs of account ${account.aws_account_id}`}
              text={
                account.reads_costs && account.costs_read_at ? (
                  <>
                    Read last <Time at={account.costs_read_at} />.
                  </>
                ) : (
                  'Only the costs of what CloudPilot made there, by its tags.'
                )
              }
              checked={account.reads_costs}
              disabled={!mayConnect || busy}
              onChange={(on) => void change('PUT', `/aws-accounts/${account.id}/costs`, CostAccountSchema, { on })}
            />
            {account.reads_costs && account.costs_error ? (
              <p className="ps-6.5 text-sm text-warning">{account.costs_error}</p>
            ) : null}
          </div>
        ))}
        {failure ? <ErrorState failure={failure} /> : null}
      </div>
    </Section>
  )
}
