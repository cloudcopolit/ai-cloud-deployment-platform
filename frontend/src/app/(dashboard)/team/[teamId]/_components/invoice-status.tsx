import { StatusBadge } from '@/components/app/status-badge'
import type { InvoiceSummary } from '@/lib/api/schemas'

export function InvoiceStatus({ invoice }: { invoice: InvoiceSummary }) {
  if (invoice.status === 'PAID') return <StatusBadge label="Paid" tone="ok" />
  if (invoice.status === 'VOID') return <StatusBadge label="Taken back" tone="muted" />
  if (invoice.late) return <StatusBadge label="Late" tone="bad" />
  return <StatusBadge label="Open" tone="warn" />
}
