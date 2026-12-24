'use client'

import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { useState } from 'react'

/** One store of answers for the signed-in pages, so that two parts of a page that show the same thing
 *  never disagree. It ends with the page: nothing of a customer is kept in the browser. */
export function QueryProvider({ children }: { children: React.ReactNode }) {
  const [client] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          // a failure is told by the page, and the next question of a live part is the next try
          queries: { retry: false, staleTime: Infinity, refetchOnReconnect: true, refetchOnWindowFocus: false }
        }
      })
  )
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>
}
