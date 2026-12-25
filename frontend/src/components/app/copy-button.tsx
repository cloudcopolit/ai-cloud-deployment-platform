'use client'

import { useState } from 'react'
import { Check, Copy } from 'lucide-react'

import { Button } from '@/components/ui/button'
import { useText } from '#text'

/** Copies, and says whether it worked, next to the thing that was copied. */
export function CopyButton({ text, what }: { text: string; what: string }) {
  const t = useText()
  const label = t('Copy {what}', { what })
  const [state, setState] = useState<'' | 'copied' | 'failed'>('')
  async function copy() {
    try {
      await navigator.clipboard.writeText(text)
      setState('copied')
    } catch {
      setState('failed')
    }
    setTimeout(() => setState(''), 2000)
  }
  return (
    <>
      <Button type="button" variant="ghost" size="icon-sm" aria-label={label} title={label} onClick={() => void copy()}>
        {state === 'copied' ? <Check className="text-success" aria-hidden /> : <Copy aria-hidden />}
      </Button>
      <span role="status" className="sr-only">
        {state === 'copied' ? t('Copied') : state === 'failed' ? t('The browser did not allow copying') : ''}
      </span>
    </>
  )
}
