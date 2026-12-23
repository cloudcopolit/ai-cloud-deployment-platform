'use client'

import { OctagonX } from 'lucide-react'

import { Button } from '@/components/ui/button'

/** The page broke, not the application: the menu stays, and trying again is one click. */
export default function DashboardError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return (
    <div role="alert" className="rounded-2xl border border-destructive/40 bg-destructive/5 p-6">
      <div className="flex items-start gap-3">
        <OctagonX className="mt-0.5 size-5 shrink-0 text-destructive" aria-hidden />
        <div className="space-y-2">
          <h1 className="font-semibold">This page could not be shown</h1>
          <p className="text-sm text-muted-foreground">
            Nothing you did is lost. Try again; if it keeps happening, send us the code below.
          </p>
          {error.digest ? <p className="font-mono text-xs text-muted-foreground">Error {error.digest}</p> : null}
          <Button type="button" variant="outline" onClick={reset}>
            Try again
          </Button>
        </div>
      </div>
    </div>
  )
}
