'use client'

import dynamic from 'next/dynamic'
import { useEffect, useState } from 'react'

import { useText } from '#text'

const Finder = dynamic(() => import('./finder').then((file) => file.Finder), { ssr: false })

/** Opens "Go to", also with Ctrl K. The list is fetched when it is asked for. */
export function FinderButton({ className, children }: { className: string; children: React.ReactNode }) {
  const t = useText()
  const [open, setOpen] = useState(false)
  useEffect(() => {
    const press = (event: KeyboardEvent) => {
      if (event.key.toLowerCase() !== 'k' || !(event.metaKey || event.ctrlKey)) return
      event.preventDefault()
      setOpen((was) => !was)
    }
    addEventListener('keydown', press)
    return () => removeEventListener('keydown', press)
  }, [])
  return (
    <>
      <button type="button" onClick={() => setOpen(true)} className={className}>
        <span className="sr-only">{t('Go to')}</span>
        {children}
      </button>
      {open ? <Finder onClose={() => setOpen(false)} /> : null}
    </>
  )
}
