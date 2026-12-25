import { LogoMark } from '@/components/brand/logo'
import { GitHubMark } from '@/components/brand/logo'
import { Magnet, Rise, Tilt, Title } from '@/components/motion/parts'
import { buttonVariants } from '@/components/ui/button'
import type { Plain } from '@/lib/text/say'
import { cn } from '@/lib/utils'
import { useText } from '#text'
import { nameOf, SKIPPED, StackLogo, type LogoName } from './logos'

const WIDTH = 'mx-auto max-w-6xl px-4 sm:px-6'

/** A part of the page: a heading, a sentence beside it, and what belongs to it. */
export function Band({
  id,
  title,
  intro,
  tinted,
  wide,
  children
}: {
  id: string
  title: Plain
  intro?: Plain
  tinted?: boolean
  /** the content runs from edge to edge */
  wide?: boolean
  children: React.ReactNode
}) {
  const t = useText()
  return (
    <section aria-labelledby={id} className={cn('relative border-t py-20 sm:py-24', tinted && 'bg-card')}>
      <div className={cn(WIDTH, 'flex flex-wrap items-end justify-between gap-x-12 gap-y-5')}>
        <Title id={id} className="max-w-[38rem] scroll-mt-24 text-4xl leading-none sm:text-6xl rtl:leading-snug rtl:sm:text-5xl">
          {t(title)}
        </Title>
        {intro ? <p className="max-w-[26rem] text-lg text-muted-foreground">{t(intro)}</p> : null}
      </div>
      <div className={cn('mt-10', !wide && WIDTH)}>{children}</div>
    </section>
  )
}

const ON_AWS = ['CloudFront', 'Fargate', 'RDS', 'ElastiCache', 'S3', 'Secrets Manager', 'CloudWatch']

export function BuiltOnAws() {
  const t = useText()
  return (
    <section aria-labelledby="aws" className="relative border-t bg-card py-9">
      <div className={cn(WIDTH, 'flex flex-wrap items-center justify-between gap-x-10 gap-y-5')}>
        <div className="flex items-center gap-5">
          <StackLogo name="aws" className="h-9 w-14" />
          <h2 id="aws" className="text-xl font-semibold sm:text-2xl">
            {t('Built on AWS, in your own account')}
          </h2>
        </div>
        <ul dir="ltr" className="flex flex-wrap gap-x-5 gap-y-1.5 text-[0.9375rem] text-muted-foreground">
          {ON_AWS.map((name) => (
            <li key={name}>{name}</li>
          ))}
        </ul>
      </div>
    </section>
  )
}

/** The name of a tool with a line through it. */
function Struck({ name }: { name: LogoName }) {
  return (
    <span dir="ltr" className="inline-flex items-center gap-3 text-muted-foreground">
      <StackLogo name={name} className="size-8" />
      <s className="decoration-destructive decoration-2">{nameOf(name)}</s>
    </span>
  )
}

export function Skipped() {
  const t = useText()
  return (
    <Band
      id="skip"
      title="Skip the DevOps setup that slows you down"
      intro="These are good tools. You just do not have to learn and connect them before your first release."
    >
      <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {SKIPPED.map(({ tools, instead }, i) => (
          <li key={instead} className="grid">
            <Rise after={i % 3} className="grid">
              <Tilt className="p-6">
                <div className="flex flex-wrap gap-x-5 gap-y-2.5">
                  {tools.map((name) => (
                    <Struck key={name} name={name} />
                  ))}
                </div>
                <p className="mt-4 text-lg leading-snug font-medium">{t(instead)}</p>
              </Tilt>
            </Rise>
          </li>
        ))}
      </ul>
    </Band>
  )
}

const PLACES: { logo: LogoName; name: Plain; text: Plain; pays: Plain }[] = [
  {
    logo: 'aws',
    name: 'Your AWS account',
    text: 'Containers on Fargate behind CloudFront, with HTTPS from the first release. We enter through a role you create, and its limits are yours.',
    pays: 'You pay AWS directly.'
  },
  {
    logo: 'linux',
    name: 'Your own server',
    text: 'Docker containers on your Linux machine. A small program on it calls us, so no port is opened. Your database is saved every day.',
    pays: 'You pay for your server, as today.'
  }
]

export function Places() {
  const t = useText()
  return (
    <Band
      id="places"
      title="Your AWS account, or your own server"
      intro="Both work the same way: the same analysis, the same plan, the same approval."
    >
      <div className="grid gap-4 md:grid-cols-2">
        {PLACES.map(({ logo, name, text, pays }, i) => (
          <Rise key={name} after={i} className="grid">
            <Tilt className="flex flex-col p-6 sm:p-8">
              <StackLogo name={logo} className="h-11 w-14 object-left rtl:object-right" />
              <h3 className="mt-5 text-2xl font-semibold">{t(name)}</h3>
              <p className="mt-3 text-muted-foreground">{t(text)}</p>
              <p className="mt-auto pt-6 font-medium">{t(pays)}</p>
            </Tilt>
          </Rise>
        ))}
      </div>
    </Band>
  )
}

const CONTROL: [Plain, Plain][] = [
  ['A budget that holds', 'A plan above the monthly budget cannot be approved.'],
  ['A second person', 'Ask for two people where it matters.'],
  ['Secrets go one way', 'You set and replace them. They are never shown again.'],
  ['Nothing kept that we do not need', 'We store no source code and no AWS keys.']
]

export function Control() {
  const t = useText()
  return (
    <section aria-labelledby="control" className="relative border-t py-20 sm:py-24">
      <div className={cn(WIDTH, 'grid gap-x-16 gap-y-10 md:grid-cols-2')}>
        <Title id="control" className="scroll-mt-24 text-4xl leading-none sm:text-6xl rtl:leading-snug rtl:sm:text-5xl">
          {t('What stays in your hands')}
        </Title>
        <dl className="divide-y">
          {CONTROL.map(([name, text]) => (
            <div key={name} className="py-5 first:pt-0">
              <dt className="text-xl font-semibold">{t(name)}</dt>
              <dd className="mt-1 text-muted-foreground">{t(text)}</dd>
            </div>
          ))}
        </dl>
      </div>
    </section>
  )
}

export function Start() {
  const t = useText()
  return (
    <section aria-labelledby="start" className="relative border-t py-24 text-center sm:py-32">
      <div className={cn(WIDTH, 'grid justify-items-center')}>
        <Rise>
          <LogoMark className="size-28" />
        </Rise>
        <Title id="start" className="mt-6 max-w-3xl text-4xl leading-none sm:text-6xl rtl:leading-snug rtl:sm:text-5xl">
          {t('See the plan for your own repository')}
        </Title>
        <Magnet href={t.to('/login')} className={cn(buttonVariants({ size: 'lg' }), 'mt-8 h-12 px-5 text-base')}>
          <GitHubMark className="size-5" />
          {t('Start with GitHub')}
        </Magnet>
        <p className="mt-4 text-sm text-muted-foreground">
          {t('Signing in reads your name, picture and e-mail address, nothing else.')}
        </p>
      </div>
    </section>
  )
}
