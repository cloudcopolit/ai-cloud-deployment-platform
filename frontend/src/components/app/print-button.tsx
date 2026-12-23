'use client'

import { Printer } from 'lucide-react'

import { Button } from '@/components/ui/button'
import { useText } from '#text'

export function PrintButton() {
  const t = useText()
  return (
    <Button variant="outline" className="print:hidden" onClick={() => window.print()}>
      <Printer aria-hidden /> {t('Print or save as PDF')}
    </Button>
  )
}
