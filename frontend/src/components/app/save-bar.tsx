'use client'

import { useEffect } from 'react'
import { Check } from 'lucide-react'

import { Button } from '@/components/ui/button'

/** The browser asks before a tab with unsaved work is closed or reloaded. */
export function useLeaveWarning(unsaved: boolean) {
  useEffect(() => {
    if (!unsaved) return
    const ask = (event: BeforeUnloadEvent) => event.preventDefault()
    window.addEventListener('beforeunload', ask)
    return () => window.removeEventListener('beforeunload', ask)
  }, [unsaved])
}

/** Stays in view as long as something is not saved, and says what. */
export function SaveBar({
  changed,
  state,
  said = 'Saved. The next deployment uses these settings.',
  onDiscard
}: {
  /** names of the changed settings, for people */
  changed: string[]
  state: 'editing' | 'saving' | 'saved' | 'failed'
  /** what saving meant */
  said?: string
  onDiscard: () => void
}) {
  useLeaveWarning(changed.length > 0)
  if (!changed.length && state !== 'saved') return null
  return (
    <div
      role="status"
      className="sticky bottom-3 z-10 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-border-strong bg-popover px-4 py-2.5 text-sm shadow-lg"
    >
      {changed.length ? (
        <>
          <span className="min-w-0">
            <span className="font-medium">{state === 'failed' ? 'Not saved.' : 'Not saved yet:'}</span> {changed.join(', ')}
          </span>
          <span className="flex gap-2">
            <Button type="button" variant="outline" size="sm" onClick={onDiscard} disabled={state === 'saving'}>
              Discard
            </Button>
            <Button type="submit" size="sm" disabled={state === 'saving'}>
              {state === 'saving' ? 'Saving…' : state === 'failed' ? 'Try again' : 'Save'}
            </Button>
          </span>
        </>
      ) : (
        <span className="flex items-center gap-1.5">
          <Check className="size-4 text-success" aria-hidden /> {said}
        </span>
      )}
    </div>
  )
}
