import Link from '@/components/app/link'
import { Suspense } from 'react'

import { Cell, Cells } from '@/components/app/cells'
import { PageHeader } from '@/components/app/page-header'
import { PrintButton } from '@/components/app/print-button'
import { EmptyState, ErrorState } from '@/components/app/states'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { MonthReportSchema, type MonthReport } from '@/lib/api/schemas'
import { apiGet } from '@/lib/api/server'
import { monthName } from '@/lib/billing'
import { formatUsd } from '@/lib/format'
import { ArabicTexts } from '@/lib/text/arabic-texts'
import { LANGUAGES, type Language } from '@/lib/text/language'
import type { Say } from '@/lib/text/say'
import { sayIn } from '@/lib/text/server'
import { EnvironmentReport } from './_components/environment-report'
import { minutes, monthNear } from './_components/numbers'

export const metadata = { title: 'Report' }

type Params = Promise<{ teamId: string; clientId: string }>
type Search = Promise<{ month?: string; language?: string }>

export default function ReportPage(props: { params: Params; searchParams: Search }) {
  return (
    <Suspense fallback={<Skeleton className="h-96 w-full rounded-xl" />}>
      <ReportContent {...props} />
    </Suspense>
  )
}

async function ReportContent({ params, searchParams }: { params: Params; searchParams: Search }) {
  const [{ clientId, teamId }, { month, language }] = await Promise.all([params, searchParams])
  const asked = month && /^\d{4}-\d{2}$/.test(month) ? `?month=${month}-01` : ''
  const answer = await apiGet(`/clients/${clientId}/report${asked}`, MonthReportSchema)
  if (!answer.ok) return <ErrorState failure={answer} />
  const report = answer.data
  const shown: Language = language === 'ar' || language === 'en' ? language : report.language
  const t = sayIn(shown)
  const base = `/team/${teamId}/clients/${clientId}/report`
  const page = <ReportSheet report={report} t={t} base={base} />
  return (
    <div lang={shown} dir={LANGUAGES[shown].direction} className="space-y-6 print:space-y-5">
      {shown === 'ar' ? <ArabicTexts>{page}</ArabicTexts> : page}
    </div>
  )
}

function ReportSheet({ report, t, base }: { report: MonthReport; t: Say; base: string }) {
  const other: Language = t.language === 'ar' ? 'en' : 'ar'
  const month = report.first.slice(0, 7)
  const to = (at: string, language: Language = t.language) => `${base}?month=${at}&language=${language}`
  const goesOn = monthNear(report.first, 0, 'last') !== report.last
  const name = monthName(report.first, t.language)
  const environments = report.projects.flatMap((project) => project.environments)
  return (
    <>
      <PageHeader
        title={t.rich('Report for {client}', { client: <bdi>{report.client}</bdi> })}
        description={
          goesOn
            ? t.rich('{month} until {day}, by {team}', {
                month: name,
                day: Number(report.last.slice(8)),
                team: <bdi>{report.team}</bdi>
              })
            : t.rich('{month}, by {team}', { month: name, team: <bdi>{report.team}</bdi> })
        }
        actions={
          <div className="flex flex-wrap items-center gap-2 print:hidden">
            <Button asChild variant="outline">
              <Link href={to(monthNear(report.first, -1))}>{t('The month before')}</Link>
            </Button>
            {goesOn ? null : (
              <Button asChild variant="outline">
                <Link href={to(monthNear(report.first, 1))}>{t('The month after')}</Link>
              </Button>
            )}
            <Button asChild variant="outline">
              <Link href={to(month, other)} lang={other} hrefLang={other}>
                {LANGUAGES[other].name}
              </Link>
            </Button>
            <PrintButton />
          </div>
        }
      />
      <InShort report={report} t={t} />
      {environments.length ? null : (
        <EmptyState title={t('Nothing to report yet')}>
          {t('No project of this client had an environment in this month.')}
        </EmptyState>
      )}
      {report.projects.map((project) => (
        <section key={project.id} aria-labelledby={project.id} className="space-y-4 border-t-2 border-foreground pt-4">
          <div>
            <h2 id={project.id} className="text-xl font-semibold">
              <bdi>{project.name}</bdi>
            </h2>
            {project.description ? (
              <p dir="auto" className="text-muted-foreground">
                {project.description}
              </p>
            ) : null}
          </div>
          {project.environments.map((environment) => (
            <EnvironmentReport key={environment.id} environment={environment} t={t} />
          ))}
        </section>
      ))}
      <aside aria-label={t('How this was counted')} className="border-t pt-4 text-sm text-muted-foreground">
        <p className="max-w-prose">
          {t(
            'Each application is opened from outside once a minute. It counts as not reachable from the moment several attempts in a row failed, until it answers again. Costs are those of AWS alone, by the day, in UTC.'
          )}
        </p>
      </aside>
    </>
  )
}

/** The answers to the four questions people ask first. */
function InShort({ report, t }: { report: MonthReport; t: Say }) {
  const environments = report.projects.flatMap((project) => project.environments)
  const away = environments.reduce((sum, e) => sum + e.minutes_down, 0)
  return (
    <Cells label={t('This month in short')} className="md:grid-cols-4! wide:grid-cols-4!">
      <Cell label={t('Applications that run')}>{environments.filter((e) => e.url).length}</Cell>
      <Cell label={t('New versions')}>{environments.reduce((sum, e) => sum + e.releases.length, 0)}</Cell>
      <Cell label={t('Not reachable')}>
        {away ? minutes(away, t) : t(environments.some((e) => e.watched) ? 'Not at any time' : 'Nobody looked')}
      </Cell>
      <Cell label={t('Costs at AWS')}>
        {report.aws_usd === null ? t('Nothing at AWS') : <bdi className="tabular-nums">{formatUsd(report.aws_usd)}</bdi>}
      </Cell>
    </Cells>
  )
}
