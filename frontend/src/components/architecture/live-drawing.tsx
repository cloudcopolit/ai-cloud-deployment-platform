'use client'

import { Check, Loader2, Minus, X } from 'lucide-react'
import { useEffect, useMemo, useRef } from 'react'

import { Disclosure } from '@/components/app/disclosure'
import { PartsBoard } from './parts-board'
import { hasManyContainers } from './catalog'
import { shapesOf, type PartData } from './shape'
import { Tile } from './tile'
import type { LookProps } from '@/components/board/still'
import type { Shape } from '@/components/board/shape'
import { type ArchitecturePlan, type Deployment, type DeployStep, type PlanComponent } from '@/lib/api/schemas'
import { classes } from '@/lib/classes'
import { resourceName } from '@/lib/deployments/changes'
import { isThere, partNews, type PartNews, type PartState } from '@/lib/deployments/parts'
import { containersOf, STEP_COPY, stepSummary } from '@/lib/deployments/status'
import { LANGUAGES } from '@/lib/text/language'
import type { Plain, Say } from '@/lib/text/say'
import { useText } from '#text'

const WORDS: Record<Exclude<PartState, 'none'>, Plain> = {
  unchanged: 'Not changed',
  planned: 'Planned',
  making: 'Being made',
  made: 'Made',
  waits: 'Waits for the others',
  starts: 'Starts',
  runs: 'Runs',
  failed: 'Failed',
  stopped: 'Not reached'
}

function said(t: Say, { state, note }: PartNews, part?: PlanComponent | null): string {
  if (state === 'none') return ''
  // a job runs once and ends
  const word = state === 'runs' && part?.config.role === 'job' ? t('Done') : t(WORDS[state])
  return note ? t.list([word, note]) : word
}

type LiveData = PartData & { news?: PartNews }

function Mark({ state }: { state: PartState }) {
  if (state === 'making' || state === 'starts') return <Loader2 className="size-4 shrink-0 animate-spin text-info" aria-hidden />
  if (state === 'made' || state === 'runs') return <Check className="size-4 shrink-0 text-success" aria-hidden />
  if (state === 'failed') return <X className="size-4 shrink-0 text-destructive" aria-hidden />
  if (state === 'stopped') return <Minus className="size-4 shrink-0 text-muted-foreground" aria-hidden />
  return null
}

const EDGE: Partial<Record<PartState, string>> = {
  planned: 'border-dashed border-border-strong/70',
  waits: 'border-dashed border-border-strong/70',
  stopped: 'border-dashed border-border-strong/70',
  making: 'border-info',
  starts: 'border-info',
  made: 'border-accent-strong',
  runs: 'border-accent-strong',
  failed: 'border-destructive'
}

/** A part of the design and how far it is. A word and a sign say it, the edge only repeats them. */
function LivePart({ part: { data }, dimmed, chosen }: LookProps<LiveData>) {
  const t = useText()
  const { component, icon, name, under, news } = data
  return (
    <div
      dir={LANGUAGES[t.language].direction}
      className={classes(
        'flex size-full items-center gap-2.5 rounded-lg border bg-card px-2.5 text-start transition-[opacity,border-color] duration-200',
        component ? 'cursor-pointer' : 'border-dashed',
        news && EDGE[news.state],
        chosen && 'outline-2 outline-info',
        dimmed && 'opacity-40'
      )}
    >
      <Tile src={icon} />
      <span className="min-w-0 flex-1">
        <span
          dir="auto"
          className={classes('block truncate text-sm leading-tight font-medium', t.language === 'ar' && 'text-right')}
        >
          {name}
        </span>
        <span
          className={classes('block truncate text-xs', news?.state === 'failed' ? 'text-destructive' : 'text-muted-foreground')}
        >
          {news && news.state !== 'none' ? said(t, news, component) : under}
        </span>
      </span>
      {news ? <Mark state={news.state} /> : null}
    </div>
  )
}

function PartNewsList({ news }: { news: PartNews | undefined }) {
  const t = useText()
  if (!news) return null
  return (
    <>
      <p className={news.state === 'failed' ? 'text-destructive' : undefined}>
        {news.state === 'none' ? t('This plan does not touch it.') : said(t, news)}
      </p>
      {news.resources.length ? (
        <ul className="space-y-1.5 border-t pt-3 text-xs">
          {news.resources.map(({ address, there, refused }) => (
            <li key={address} className="flex items-start gap-2">
              <span className="mt-0.5 grid size-3.5 shrink-0 place-items-center">
                {refused ? (
                  <X className="size-3.5 text-destructive" aria-label={t('Failed')} />
                ) : there ? (
                  <Check className="size-3.5 text-success" aria-label={t('Made')} />
                ) : (
                  <span className="size-1.5 rounded-full bg-border-strong" role="img" aria-label={t('Not there yet')} />
                )}
              </span>
              {resourceName(address, t)}
            </li>
          ))}
        </ul>
      ) : null}
    </>
  )
}

/** The newest lines of the step that runs, and what it counted itself. */
function NewestLog({ step, beside }: { step: DeployStep | undefined; beside: boolean }) {
  const t = useText()
  const log = Array.isArray(step?.output_data?.log_tail) ? (step.output_data.log_tail as string[]) : []
  const box = useRef<HTMLPreElement>(null)
  useEffect(() => {
    if (box.current) box.current.scrollTop = box.current.scrollHeight
  }, [log.length, log.at(-1)]) // eslint-disable-line react-hooks/exhaustive-deps -- a new line, not a new list
  if (!step) return null
  return (
    <div className="flex min-h-0 flex-col rounded-xl border bg-card">
      <p className="border-b px-3 py-2.5 text-sm">
        <span className="block font-medium">{t.known(STEP_COPY[step.step_type]?.title ?? step.step_type)}</span>
        <span className="block text-xs break-words text-muted-foreground">{stepSummary(step, t) ?? t('No lines yet.')}</span>
      </p>
      {log.length ? (
        <pre
          ref={box}
          tabIndex={0}
          aria-label={t('Newest lines')}
          dir="ltr"
          className={classes(
            'flex-1 overflow-auto p-3 font-mono text-xs leading-relaxed whitespace-pre-wrap wrap-anywhere',
            beside ? 'max-h-60 wide:max-h-none' : 'max-h-44'
          )}
        >
          {log.join('\n')}
        </pre>
      ) : (
        <ul
          className={classes(
            'flex-1 overflow-y-auto p-3 text-sm',
            beside ? 'space-y-1.5' : 'grid gap-x-6 gap-y-1.5 sm:grid-cols-2 xl:grid-cols-3'
          )}
        >
          {containersOf(step, t).map(({ name, status, note }) => (
            <li key={name} className="flex items-start gap-2">
              <span className="mt-0.5 grid size-4 shrink-0 place-items-center">
                <Mark state={status === 'SUCCESS' ? 'runs' : status === 'RUNNING' ? 'starts' : 'waits'} />
              </span>
              <span className="min-w-0">
                <bdi>{name}</bdi>
                {note ? <span className="text-muted-foreground">: {note}</span> : null}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

function withNews(shape: Shape<PartData>, news: Map<string, PartNews>, t: Say): Shape<LiveData> {
  const there = (id: string) => {
    const state = news.get(id)?.state
    return state === undefined || state === 'none' || isThere(state)
  }
  return {
    ...shape,
    faint: false,
    parts: shape.parts.map((part) => {
      const now = news.get(part.id)
      return {
        ...part,
        label: now && now.state !== 'none' ? `${part.data.name}: ${said(t, now, part.data.component)}` : part.label,
        data: { ...part.data, news: now }
      }
    }),
    links: shape.links.map((link) => ({ ...link, alive: there(link.from) && there(link.to) }))
  }
}

/** The parts of a design and how far each of them is. Every word comes from a step that reported it
 *  (`lib/deployments/parts.ts`). */
export function LiveDrawing({ deployment, plan }: { deployment: Deployment; plan: ArchitecturePlan }) {
  const t = useText()
  const shapes = useMemo(() => shapesOf(plan, t), [plan, t])
  const news = useMemo(() => partNews(deployment, plan.components, t), [deployment, plan, t])
  const live = useMemo(() => ({ wide: withNews(shapes.wide, news, t), tall: withNews(shapes.tall, news, t) }), [shapes, news, t])
  const running = deployment.steps.find((step) => step.status === 'RUNNING' || step.status === 'FAILED')
  const beside = running !== undefined && !hasManyContainers(plan.components)
  const parts = shapes.wide.parts.filter(({ id }) => news.get(id)?.state !== undefined && news.get(id)?.state !== 'none')
  return (
    <div className="space-y-3">
      {/* a drawing of many parts needs the whole width to be read */}
      <div className={classes('grid grid-cols-[minmax(0,1fr)] gap-4', beside && 'wide:grid-cols-[minmax(0,1fr)_20rem]')}>
        <PartsBoard
          {...live}
          look={LivePart}
          label={t('Drawing of the application and how far each part is. The list below says the same.')}
          details={(component) => <PartNewsList news={news.get(component.id)} />}
        />
        <div className={classes('min-h-0', beside && 'wide:relative')}>
          <div className={classes('grid', beside && 'wide:absolute wide:inset-0')}>
            <NewestLog step={running} beside={beside} />
          </div>
        </div>
      </div>
      <Disclosure title={t('The same as a list')} count={String(parts.length)}>
        <ul className="grid gap-x-8 gap-y-1.5 pt-2 text-sm sm:grid-cols-2 xl:grid-cols-3">
          {parts.map(({ id, data }) => {
            const now = news.get(id)
            return now ? (
              <li key={id} className="flex items-center gap-2">
                <span className="grid size-4 place-items-center">
                  <Mark state={now.state} />
                </span>
                <span className="min-w-0 truncate">{data.name}</span>
                <span className="text-muted-foreground">{said(t, now, data.component)}</span>
              </li>
            ) : null
          })}
        </ul>
      </Disclosure>
    </div>
  )
}
