import { useSyncExternalStore } from 'react'

import type { Answer, Project, Team } from '@/lib/api/schemas'
import { ENGLISH, type Plain, type Say } from '@/lib/text/say'

/** What the next question is about: the page somebody looks at. */
export type Subject = {
  /** the same key: the next question follows the last one */
  key: string
  label: string
  team: Team
  body: { environment_id: string } | { deployment_id: string } | { team_id: string }
}

export function subjectOf(pathname: string, teams: Team[], projects: Project[], t: Say = ENGLISH): Subject | null {
  const [area, id, part, item] = pathname.split('/').filter(Boolean)
  const project = area === 'projects' ? projects.find((one) => one.id === id) : undefined
  const team =
    teams.find((one) => one.id === (area === 'team' ? id : project?.team_id)) ?? teams.find((one) => one.assistant) ?? teams[0]
  if (!team) return null
  if (project && item && item !== 'new') {
    if (part === 'environments') {
      const environment = project.environments.find((one) => one.id === item)
      const label = t('{environment} of {project}', {
        environment: environment?.name ?? t('one environment'),
        project: project.name
      })
      return { key: item, label, team, body: { environment_id: item } }
    }
    if (part === 'deployments')
      return {
        key: item,
        label: t('this deployment of {project}', { project: project.name }),
        team,
        body: { deployment_id: item }
      }
  }
  return { key: team.id, label: t('everything of {team}', { team: team.name }), team, body: { team_id: team.id } }
}

/** Questions that fit the page, for somebody who does not know what to ask. */
export function examplesFor(subject: Subject): Plain[] {
  if ('deployment_id' in subject.body) return ['What happened here?', 'What do I have to do now?']
  if ('environment_id' in subject.body)
    return ['Is anything wrong here?', 'Why did the last deployment fail?', 'Is it bigger than it has to be?']
  return ['What needs attention?', 'How do I add my own domain?', 'How do I go back to an earlier release?']
}

export const CERTAINTY: Record<Answer['certainty'], Plain> = {
  shown: 'What it looked at shows this.',
  likely: 'It fits what was found, but nothing proves it.',
  unknown: 'What it looked at does not say.'
}

export type Block = { kind: 'text'; text: string } | { kind: 'list'; items: string[] }

/** The answer is text with lists, and stays text: a link or a tag in it could come from a log. */
export function blocksOf(text: string): Block[] {
  const blocks: Block[] = []
  for (const line of text.split('\n')) {
    const item = /^\s*(?:[-*•]|\d+[.)])\s+(.*)$/.exec(line)?.[1]
    const last = blocks.at(-1)
    if (item !== undefined) {
      if (last?.kind === 'list') last.items.push(item)
      else blocks.push({ kind: 'list', items: [item] })
    } else if (line.trim()) blocks.push({ kind: 'text', text: line.trim() })
  }
  return blocks
}

/** `code` stands out; everything else is as written. */
export function partsOf(text: string): { code: boolean; text: string }[] {
  return text
    .split(/`([^`]+)`/)
    .map((part, i) => ({ code: i % 2 === 1, text: part }))
    .filter((part) => part.text)
}

// A page asks through this; the panel lives in the frame around every page.
let available = false
let asked: ((question: string) => void) | null = null
const readers = new Set<() => void>()

/** The frame says whether anybody here can ask, and takes the questions. */
export function takeQuestions(take: (question: string) => void): () => void {
  asked = take
  available = true
  readers.forEach((read) => read())
  return () => {
    asked = null
    available = false
    readers.forEach((read) => read())
  }
}

export const ask = (question: string) => asked?.(question)

export function useCanAsk(): boolean {
  return useSyncExternalStore(
    (read) => {
      readers.add(read)
      return () => readers.delete(read)
    },
    () => available,
    () => false
  )
}
