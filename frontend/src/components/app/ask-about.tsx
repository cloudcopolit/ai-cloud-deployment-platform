'use client'

import { ask, useCanAsk } from '@/lib/assistant'

/** Asks the assistant about the page it stands on. Not there while nobody can ask. */
export function AskAbout({ question, children }: { question: string; children: React.ReactNode }) {
  if (!useCanAsk()) return null
  return (
    <button
      type="button"
      onClick={() => ask(question)}
      className="inline-flex min-h-6 cursor-pointer items-center text-sm font-medium underline underline-offset-4"
    >
      {children}
    </button>
  )
}
