import { useState } from 'react'

import { apiFetch } from '@/lib/api/client'
import { EstimateSchema, type Estimate } from '@/lib/api/schemas'
import { useLive } from '@/lib/query/use-live'
import { useSettled } from '@/lib/use-settled'

/** The price of what is on the form now, before it is saved. */
export function useEstimate(environmentId: string, saved: Estimate | null, settings: unknown): Estimate | null {
  const body = useSettled(JSON.stringify({ settings }), 400)
  const [first] = useState(body)
  const path = `/environments/${environmentId}/estimate`
  const { data } = useLive({
    path,
    about: body,
    schema: EstimateSchema,
    ask: (signal) => apiFetch(path, EstimateSchema, { method: 'POST', body: JSON.parse(body), signal }),
    initial: body === first ? (saved ?? undefined) : undefined,
    keep: true
  })
  return data ?? saved
}
