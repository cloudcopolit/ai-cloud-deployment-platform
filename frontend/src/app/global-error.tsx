'use client'

import { FONTS } from '@/lib/fonts'
import './globals.css'

/** The last resort, when even the frame of the page breaks. It needs nothing that could break too. */
export default function GlobalError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return (
    <html lang="en" className={FONTS}>
      <body className="bg-background text-foreground antialiased">
        <title>Something broke · CloudPilot</title>
        <main className="mx-auto flex min-h-svh max-w-md flex-col justify-center gap-5 p-6">
          <p className="font-semibold">CloudPilot</p>
          <div className="space-y-2">
            <h1 className="text-2xl font-semibold">This page could not be shown</h1>
            <p className="text-muted-foreground">
              Your applications go on running: they do not depend on this page. Try again, and if it keeps happening, send us the
              code below.
            </p>
            {error.digest ? <p className="font-mono text-xs text-muted-foreground">Error {error.digest}</p> : null}
          </div>
          <button
            type="button"
            onClick={reset}
            className="h-(--control-lg) self-start rounded-lg bg-primary px-4 text-sm font-medium text-primary-foreground"
          >
            Try again
          </button>
        </main>
      </body>
    </html>
  )
}
