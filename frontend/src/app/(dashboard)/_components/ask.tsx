'use client'

import dynamic from 'next/dynamic'
import { useEffect, useRef, useState } from 'react'
import { MessageCircleQuestion } from 'lucide-react'

import { usePage } from '@/components/app/link'
import { Button } from '@/components/ui/button'
import type { Project, Team } from '@/lib/api/schemas'
import { subjectOf, takeQuestions } from '@/lib/assistant'
import { may } from '@/lib/permissions'
import { useText } from '#text'

// most visits of a page ask nothing
const AskPanel = dynamic(() => import('./ask-panel').then((all) => all.AskPanel), { ssr: false })

/** The assistant, on every page. Its panel stays open beside the page while somebody walks around. */
export function Ask({ teams, projects }: { teams: Team[]; projects: Project[] }) {
  const t = useText()
  const page = usePage()
  const [open, setOpen] = useState(false)
  const [wanted, setWanted] = useState<string | null>(null)
  const button = useRef<HTMLButtonElement>(null)
  const available = teams.some((team) => team.assistant)
  // somebody who can turn it on learns that it exists
  const shown = available || teams.some((team) => may(team, 'members'))

  useEffect(() => {
    if (!available) return
    return takeQuestions((question) => {
      setWanted(question)
      setOpen(true)
    })
  }, [available])

  // on a wide screen the page makes room, so that both can be read
  useEffect(() => {
    document.documentElement.toggleAttribute('data-ask', open)
    return () => document.documentElement.removeAttribute('data-ask')
  }, [open])

  const subject = subjectOf(page, teams, projects, t)
  if (!shown || !subject) return null
  return (
    <>
      <Button ref={button} variant="outline" aria-expanded={open} onClick={() => setOpen((before) => !before)}>
        <MessageCircleQuestion aria-hidden />
        <span className="max-sm:sr-only">{t('Ask')}</span>
      </Button>
      {open ? (
        <AskPanel
          subject={subject}
          wanted={wanted}
          onTaken={() => setWanted(null)}
          onClose={() => {
            setOpen(false)
            button.current?.focus()
          }}
        />
      ) : null}
    </>
  )
}
