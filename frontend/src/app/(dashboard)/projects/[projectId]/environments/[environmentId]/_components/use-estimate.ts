import { useEffect, useState } from 'react'

import { apiFetch } from '@/lib/api/client'
import { EstimateSchema, type Estimate } from '@/lib/api/schemas'

/** The price of what is on the form now, before it is saved. */
export function useEstimate(environmentId: string, saved: Estimate | null, settings: unknown): Estimate | null {
  const [estimate, setEstimate] = useState(saved)
  const body = JSON.stringify({ settings })
  useEffect(() => {
    const controller = new AbortController()
    const timer = setTimeout(() => {
      apiFetch(`/environments/${environmentId}/estimate`, EstimateSchema, {
        method: 'POST',
        body: JSON.parse(body),
        signal: controller.signal
      })
        .then((result) => result.ok && setEstimate(result.data))
        .catch(() => undefined) // a newer change replaced this one
    }, 400)
    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [environmentId, body])
  return estimate
}
