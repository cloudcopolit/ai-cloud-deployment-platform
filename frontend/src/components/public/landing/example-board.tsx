'use client'

import { Board } from '@/components/board/board'
import type { LookProps } from '@/components/board/still'
import type { Link, Shape } from '@/components/board/shape'
import type { Plain } from '@/lib/text/say'
import { classes } from '@/lib/classes'
import { useText } from '#text'
import { StackLogo, type LogoName } from './logos'

/** 0 waits for a person, 1 creates, 2 prepares the database, 3 starts and checks, 4 is live. */
export type Moment = 0 | 1 | 2 | 3 | 4

type Id = 'repository' | 'cloudpilot' | 'edge' | 'site' | 'api' | 'database'
type PartState = 'done' | 'planned' | 'creating' | 'ready' | 'live'
type Thing = {
  /** a name of its own stays as it is in every language */
  name: Plain | { own: string }
  logo?: LogoName
  about?: Plain
  /** the first moment of being made, and of being there */
  made: Moment
  there: Moment
}

const THINGS: Record<Id, Thing> = {
  repository: { logo: 'github', name: 'Your repository', about: 'Read, never run', made: 0, there: 0 },
  cloudpilot: { name: { own: 'CloudPilot' }, about: 'Reads and plans', made: 0, there: 0 },
  edge: { logo: 'aws', name: { own: 'CloudFront' }, about: 'HTTPS and address', made: 1, there: 2 },
  site: { logo: 'react', name: 'Site in React', made: 1, there: 3 },
  api: { logo: 'fastapi', name: 'API in FastAPI', made: 3, there: 4 },
  database: { logo: 'postgresql', name: { own: 'PostgreSQL' }, about: 'Database', made: 1, there: 3 }
}

const stateOf = ({ made, there }: Thing, now: Moment): PartState =>
  there === 0 ? 'done' : now === 4 ? 'live' : now >= there ? 'ready' : now >= made ? 'creating' : 'planned'

const WORDS = { planned: 'Planned', creating: 'Creating', ready: 'Ready', live: 'Live' } as const satisfies Record<string, Plain>

type Data = Omit<Thing, 'name'> & { name: string; state: PartState }

function PartOfExample({ part }: LookProps<Data>) {
  const t = useText()
  const { logo, name, about, state } = part.data
  return (
    <div
      dir={t.language === 'ar' ? 'rtl' : 'ltr'}
      className={classes(
        'flex size-full items-center gap-2.5 rounded-lg border bg-popover px-3 transition-[border-color,background-color] duration-300',
        state === 'done' && 'border-border-strong/70',
        state === 'planned' && 'border-dashed border-border-strong/70 bg-card',
        state === 'creating' && 'border-info',
        (state === 'ready' || state === 'live') && 'border-accent-strong'
      )}
    >
      {logo ? (
        <StackLogo name={logo} className={logo === 'aws' ? 'w-7' : 'size-6.5'} />
      ) : (
        <StackLogo name="cloudpilot" className="size-7" />
      )}
      <span className="min-w-0 text-[0.9375rem] leading-tight">
        <span className="block font-semibold">{name}</span>
        <span className={classes('block text-[0.8125rem] text-muted-foreground', state === 'live' && 'text-accent-strong')}>
          {state === 'done' ? (about ? t(about) : null) : t(WORDS[state])}
        </span>
      </span>
    </div>
  )
}

const [WIDTH, HEIGHT] = [176, 66]
const LINKS: [Id, Id, number][] = [
  ['repository', 'cloudpilot', 0],
  ['cloudpilot', 'edge', 1],
  ['edge', 'site', 3],
  ['edge', 'api', 4],
  ['api', 'database', 4]
]
const WIDE: Record<Id, [number, number]> = {
  repository: [0, 167],
  cloudpilot: [236, 167],
  edge: [500, 167],
  site: [716, 72],
  api: [716, 262],
  database: [932, 262]
}
const TALL: Record<Id, [number, number]> = {
  repository: [0, 0],
  cloudpilot: [194, 0],
  edge: [97, 164],
  site: [8, 264],
  api: [186, 264],
  database: [186, 362]
}

/** The real design of the public repository that was timed (`measured.ts`), at one moment. */
export function ExampleBoard({ now, className }: { now: Moment; className?: string }) {
  const t = useText()
  const shape = (places: Record<Id, [number, number]>, [width, height]: [number, number], around: number[]): Shape<Data> => ({
    width,
    height,
    lines: 'step',
    parts: (Object.keys(THINGS) as Id[]).map((id) => {
      const thing = THINGS[id]
      const name = typeof thing.name === 'string' ? t(thing.name) : thing.name.own
      const [x, y] = places[id]
      return { id, label: name, x, y, width: WIDTH, height: HEIGHT, data: { ...thing, name, state: stateOf(thing, now) } }
    }),
    frames: [
      {
        id: 'aws',
        title: t('Your AWS account'),
        icon: '/logos/stack/aws.svg',
        x: around[0],
        y: around[1],
        width: around[2],
        height: around[3]
      }
    ],
    links: LINKS.map(([from, to, at]): Link => ({ from, to, kind: 'request', alive: now >= at }))
  })
  return (
    <Board
      play
      wide={shape(WIDE, [1130, 400], [476, 0, 654, 400])}
      tall={shape(TALL, [370, 456], [0, 118, 370, 338])}
      look={PartOfExample}
      label={t('The design of this app: CloudFront in front, a site in React, an API in FastAPI and PostgreSQL behind it.')}
      className={className}
    />
  )
}
