import type { Plain } from '@/lib/text/say'
import { cn } from '@/lib/utils'
import { useText } from '#text'

export function Band({
  id,
  title,
  intro,
  children,
  tinted
}: {
  id: string
  title: Plain
  intro?: Plain
  children: React.ReactNode
  tinted?: boolean
}) {
  const t = useText()
  return (
    <section aria-labelledby={id} className={cn('border-t', tinted && 'bg-muted')}>
      <div className="mx-auto max-w-6xl px-4 py-16 sm:px-6 sm:py-20">
        <h2 id={id} className="max-w-3xl scroll-mt-24 font-brand text-4xl leading-none font-semibold text-balance sm:text-5xl">
          {t(title)}
        </h2>
        {intro ? <p className="mt-4 max-w-2xl text-lg text-muted-foreground">{t(intro)}</p> : null}
        <div className="mt-10">{children}</div>
      </div>
    </section>
  )
}

const STEPS: { title: Plain; text: Plain; result: Plain }[] = [
  {
    title: 'Connect a repository',
    text: 'CloudPilot reads the files as text and finds services, ports, databases and variables. Your code is never run to understand it.',
    result: 'A report with the line of code behind each finding'
  },
  {
    title: 'Look at the design',
    text: 'It proposes what the application needs to run, writes a Dockerfile when there is none, and says why it chose each part.',
    result: 'A diagram, the alternatives and a monthly price'
  },
  {
    title: 'Approve one plan',
    text: 'You see every resource that is removed, replaced, changed or new. If anything in the plan changes, your approval no longer counts.',
    result: 'A signature that belongs to exactly this plan'
  },
  {
    title: 'Watch it run',
    text: 'The new release starts beside the old one and takes over when it answers. Logs, metrics and the way back are on the same page.',
    result: 'An address your visitors can open'
  }
]

export function HowItWorks() {
  const t = useText()
  return (
    <Band id="how-it-works" title="How it works" intro="Four steps, and in each of them you can stop." tinted>
      <ol className="grid gap-x-8 gap-y-10 sm:grid-cols-2 lg:grid-cols-4">
        {STEPS.map((step, i) => (
          <li key={step.title} className="flex flex-col border-t-2 border-foreground pt-4">
            <span className="font-brand text-2xl leading-none font-semibold text-muted-foreground" aria-hidden>
              {i + 1}
            </span>
            <h3 className="mt-3 text-lg font-semibold">{t(step.title)}</h3>
            <p className="mt-2 text-base text-muted-foreground">{t(step.text)}</p>
            <p className="mt-auto pt-4 text-sm font-medium">{t(step.result)}</p>
          </li>
        ))}
      </ol>
    </Band>
  )
}

const PLACES: [Plain, Plain, Plain][] = [
  ['It runs as', 'Containers on AWS Fargate, behind CloudFront', 'Docker containers on your Linux machine'],
  [
    'Our way in',
    'A role you create in your account, with a limit that it cannot raise',
    'A small program that calls us. It opens no port'
  ],
  [
    'Database',
    'Amazon RDS for PostgreSQL or MySQL, reachable only by your application',
    'PostgreSQL or MySQL beside your application, saved every day'
  ],
  ['HTTPS', 'From the first release', 'With your domain; the certificate renews itself'],
  ['You pay', 'AWS directly, with the price in the plan before you approve', 'For your server, as today'],
  ['When you leave', 'Everything is deleted, and a check shows that nothing is left', 'Your applications keep running']
]

export function Places() {
  const t = useText()
  return (
    <Band
      id="places"
      title="Your AWS account, or your own server"
      intro="Both work the same way: the same analysis, the same plan, the same approval."
    >
      <div className="overflow-hidden rounded-xl border">
        <table role="table" className="w-full text-start max-md:block">
          <thead role="rowgroup" className="bg-muted text-start max-md:sr-only">
            <tr role="row">
              <td role="cell" className="w-40 p-4" />
              <th role="columnheader" scope="col" className="p-4 text-start font-semibold">
                AWS
              </th>
              <th role="columnheader" scope="col" className="p-4 text-start font-semibold">
                {t('Your server')}
              </th>
            </tr>
          </thead>
          <tbody role="rowgroup" className="divide-y max-md:block">
            {PLACES.map(([what, aws, server]) => (
              <tr key={what} role="row" className="max-md:block max-md:space-y-2 max-md:p-4">
                <th role="rowheader" scope="row" className="p-4 text-start align-top font-medium max-md:block max-md:p-0">
                  {t(what)}
                </th>
                {[
                  ['AWS', t(aws)],
                  [t('Your server'), t(server)]
                ].map(([place, text]) => (
                  <td
                    key={place}
                    role="cell"
                    data-label={place}
                    className="p-4 align-top text-muted-foreground max-md:grid max-md:grid-cols-[6.5rem_minmax(0,1fr)] max-md:p-0 max-md:before:text-sm max-md:before:text-foreground max-md:before:content-[attr(data-label)]"
                  >
                    {text}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Band>
  )
}

const CONTROL: [Plain, Plain][] = [
  ['A second person', 'Ask for two people where it matters. Whoever wants a release cannot approve it there.'],
  ['A budget that holds', 'A plan above the monthly budget of an environment cannot be approved.'],
  ['Secrets go one way', 'You set them and replace them. They are stored where the application runs and never shown again.'],
  ['A log that shows tampering', 'Every decision has a name, a time and the hash of the entry before it.'],
  ['The way back', 'Bring back the release before, with its image and its values, in one step.'],
  ['Nothing kept that we do not need', 'We store no source code and no AWS keys. Logs and metrics are read where they are.']
]

export function Control() {
  const t = useText()
  return (
    <Band id="control" title="What stays in your hands" tinted>
      <dl className="grid gap-x-12 gap-y-8 sm:grid-cols-2 lg:grid-cols-3">
        {CONTROL.map(([title, text]) => (
          <div key={title}>
            <dt className="text-lg font-semibold">{t(title)}</dt>
            <dd className="mt-1.5 text-base text-muted-foreground">{t(text)}</dd>
          </div>
        ))}
      </dl>
    </Band>
  )
}

const UNDERSTOOD: [Plain, Plain][] = [
  ['Languages', 'Node.js, Python, Go, Java, Ruby, PHP, .NET, Rust, and anything with a Dockerfile'],
  ['Kinds', 'Websites, APIs, workers, static sites, and applications of many services from their Compose file'],
  ['Data', 'PostgreSQL, MySQL, and caches that speak the Redis protocol'],
  ['Ways to work', 'The browser, a command line, and new releases when you push']
]

export function Understood() {
  const t = useText()
  return (
    <Band id="understood" title="What it understands">
      <dl className="divide-y border-y">
        {UNDERSTOOD.map(([title, text]) => (
          <div key={title} className="grid gap-x-8 gap-y-1 py-4 sm:grid-cols-[12rem_minmax(0,1fr)]">
            <dt className="font-semibold">{t(title)}</dt>
            <dd className="text-muted-foreground">{t(text)}</dd>
          </div>
        ))}
      </dl>
    </Band>
  )
}
