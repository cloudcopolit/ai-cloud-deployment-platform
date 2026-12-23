import { useRouter } from 'next/navigation'
import { useState } from 'react'
import type { z } from 'zod'

import { apiFetch } from '@/lib/api/client'
import { dataOf, type ApiFailure } from '@/lib/api/result'

/** One change at a time: send it, show why it failed, or read the page again. */
export function useChange() {
  const router = useRouter()
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<ApiFailure | null>(null)

  async function change<T>(
    method: 'POST' | 'PUT' | 'PATCH' | 'DELETE',
    path: string,
    schema: z.ZodType<T>,
    body?: unknown
  ): Promise<T | null> {
    setBusy(true)
    setFailure(null)
    const result = await apiFetch(path, schema, { method, body })
    setBusy(false)
    if (!result.ok) {
      setFailure(result)
      return null
    }
    router.refresh()
    return dataOf(result)
  }

  return { busy, failure, change }
}
