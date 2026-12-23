'use client'

import { Button } from '@/components/ui/button'

export default function ConsoleError({ reset }: { reset: () => void }) {
  return (
    <div role="alert" className="space-y-3 rounded-xl border border-destructive/40 bg-destructive/5 p-5">
      <p className="font-medium">This page could not be shown.</p>
      <Button size="sm" variant="outline" onClick={reset}>
        Try again
      </Button>
    </div>
  )
}
