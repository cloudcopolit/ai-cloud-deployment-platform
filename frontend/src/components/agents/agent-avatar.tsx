'use client'

import {
  Activity,
  Check,
  Container,
  DraftingCompass,
  FileCode2,
  GitBranch,
  Hammer,
  MessageCircleQuestion,
  Rocket,
  ScanSearch,
  Server,
  ShieldCheck,
  Workflow,
  Wrench,
  X,
  type LucideIcon
} from 'lucide-react'

import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import type { AgentKey, AgentProfile } from '@/lib/agents'
import { cn } from '@/lib/utils'

const SIZES = { sm: 'size-8 [&_svg]:size-4', md: 'size-10 [&_svg]:size-5' } as const

const ICONS: Record<AgentKey, LucideIcon> = {
  ORCHESTRATOR: Workflow,
  ANALYSIS: ScanSearch,
  DOCKERFILE: Container,
  REPAIR: Wrench,
  ARCHITECTURE: DraftingCompass,
  TERRAFORM: FileCode2,
  REVIEW: ShieldCheck,
  BUILD: Hammer,
  DEPLOYMENT: Rocket,
  SERVER: Server,
  DELIVERY: GitBranch,
  WATCH: Activity,
  ASSISTANT: MessageCircleQuestion
}

/** The sign of an agent. While it works, its frame is blue; the word beside it says the same. */
export function AgentPortrait({
  agent,
  size = 'md',
  working = false,
  className
}: {
  agent: AgentProfile
  size?: keyof typeof SIZES
  working?: boolean
  className?: string
}) {
  const Icon = ICONS[agent.key]
  return (
    <span
      aria-hidden
      className={cn(
        'grid shrink-0 place-items-center rounded-lg border bg-secondary text-foreground',
        working && 'border-info text-info',
        SIZES[size],
        className
      )}
    >
      <Icon strokeWidth={1.75} />
    </span>
  )
}

/** What an agent does and never does. */
export function AgentCard({ agent, working, children }: { agent: AgentProfile; working?: boolean; children?: React.ReactNode }) {
  return (
    <div className="space-y-3 text-sm">
      <div className="flex items-start gap-3">
        <AgentPortrait agent={agent} working={working} />
        <div className="min-w-0">
          <p className="text-base leading-snug font-semibold">{agent.name}</p>
          <p className="text-muted-foreground">{agent.tagline}</p>
        </div>
      </div>
      <ul className="space-y-1">
        {agent.does.map((d) => (
          <li key={d} className="flex gap-2">
            <Check className="mt-0.5 size-4 shrink-0 text-success" aria-hidden />
            <span>{d}</span>
          </li>
        ))}
        {agent.never.map((d) => (
          <li key={d} className="flex gap-2 text-muted-foreground">
            <X className="mt-0.5 size-4 shrink-0 text-destructive" aria-hidden />
            <span>
              <span className="sr-only">Never: </span>
              {d}
            </span>
          </li>
        ))}
      </ul>
      <p className="text-xs text-muted-foreground">{agent.how}</p>
      {children}
    </div>
  )
}

/**
 * An agent's avatar (and optionally its name) that opens a card about the agent. Keyboard and
 * touch friendly: it is a button with a popover, not a hover-only tooltip.
 */
export function AgentAvatar({
  agent,
  size = 'md',
  showName = false,
  working = false,
  details,
  className
}: {
  agent: AgentProfile
  size?: keyof typeof SIZES
  showName?: boolean
  working?: boolean
  /** Live facts for this run (status, model, tokens…), shown under the profile. */
  details?: React.ReactNode
  className?: string
}) {
  return (
    <Popover>
      <PopoverTrigger
        className={cn(
          'group inline-flex items-center gap-2.5 rounded-xl text-start outline-offset-4',
          showName && 'pe-1',
          className
        )}
        aria-label={`About the ${agent.name}`}
      >
        <AgentPortrait agent={agent} size={size} working={working} />
        {showName ? <span className="font-medium underline-offset-4 group-hover:underline">{agent.name}</span> : null}
      </PopoverTrigger>
      <PopoverContent align="start" className="w-[22rem]">
        <AgentCard agent={agent}>{details}</AgentCard>
      </PopoverContent>
    </Popover>
  )
}
