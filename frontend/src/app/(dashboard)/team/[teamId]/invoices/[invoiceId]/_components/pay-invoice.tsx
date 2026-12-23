'use client'

import { useState } from 'react'
import { Printer } from 'lucide-react'

import { ErrorState, Notice } from '@/components/app/states'
import { Button } from '@/components/ui/button'
import { apiFetch } from '@/lib/api/client'
import type { ApiFailure } from '@/lib/api/result'
import { PaymentPageSchema, type Invoice } from '@/lib/api/schemas'
import { dayName, formatMoney } from '@/lib/billing'

export function PrintButton() {
  return (
    <Button variant="outline" className="print:hidden" onClick={() => window.print()}>
      <Printer aria-hidden /> Print or save as PDF
    </Button>
  )
}

/** The ways to pay an open invoice. The payment page belongs to somebody else: we never see a card. */
export function PayInvoice({ invoice: i }: { invoice: Invoice }) {
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<ApiFailure | null>(null)

  async function pay() {
    setBusy(true)
    setFailure(null)
    const answer = await apiFetch(`/invoices/${i.id}/pay`, PaymentPageSchema, { method: 'POST', body: {} })
    if (answer.ok) {
      window.location.assign(answer.data.url)
      return
    }
    setBusy(false)
    setFailure(answer)
  }

  return (
    <div className="space-y-4 print:hidden">
      <Notice
        tone={i.late ? 'warning' : 'info'}
        title={`${formatMoney(i.total, i.currency)} ${i.late ? 'were due on' : 'to pay until'} ${dayName(i.due_at)}`}
      >
        <div className="space-y-3">
          <p>
            {i.late
              ? 'New analyses and deployments wait until it is paid. What runs keeps running.'
              : 'If it is not paid until then, new work of the team waits. What runs keeps running in any case.'}
          </p>
          {i.can_pay_online ? (
            <div className="space-y-1.5">
              <Button onClick={() => void pay()} disabled={busy}>
                {busy ? 'Opening the payment page…' : 'Pay online'}
              </Button>
              <p className="text-xs">You go to the page of our payment provider. We never see the number of your card.</p>
            </div>
          ) : null}
          {i.bank_details ? (
            <div>
              <p className="font-medium text-foreground">{i.can_pay_online ? 'Or by bank transfer' : 'By bank transfer'}</p>
              <p className="whitespace-pre-line">{i.bank_details}</p>
              <p>
                Write <span className="font-mono text-foreground">{i.name}</span> on the transfer. We note it by hand, so it can
                take some days until it shows here.
              </p>
            </div>
          ) : null}
          {!i.can_pay_online && !i.bank_details ? <p>Somebody who may pay for the team can do that here.</p> : null}
        </div>
      </Notice>
      {failure ? <ErrorState failure={failure} /> : null}
    </div>
  )
}
