'use client'

import { useState } from 'react'
import { Check, Copy } from 'lucide-react'

import { Button } from '@/components/ui/button'

/** A value CloudPilot shows once and does not keep: an invitation link, a token. */
export function CopyOnce({ label, value, children }: { label: string; value: string; children: React.ReactNode }) {
  const [copied, setCopied] = useState(false)
  return (
    <div role="status" className="space-y-2 rounded-xl border border-success/50 bg-success/5 p-4 text-sm">
      <p>{children}</p>
      <div className="flex flex-wrap items-center gap-2">
        <code aria-label={label} className="min-w-0 flex-1 rounded-lg border bg-background px-3 py-2 text-xs break-all">
          {value}
        </code>
        <Button
          type="button"
          variant="outline"
          onClick={() => {
            void navigator.clipboard.writeText(value).then(() => setCopied(true))
          }}
        >
          {copied ? <Check aria-hidden /> : <Copy aria-hidden />} {copied ? 'Copied' : 'Copy'}
        </Button>
      </div>
    </div>
  )
}
