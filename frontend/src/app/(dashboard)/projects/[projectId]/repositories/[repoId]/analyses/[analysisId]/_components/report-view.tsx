'use client'

import { useState } from 'react'
import { AlertTriangle, Check, Info, OctagonX, X } from 'lucide-react'

import { DataTable } from '@/components/app/data-table'
import { Disclosure } from '@/components/app/disclosure'
import { Section } from '@/components/app/section'
import { Button } from '@/components/ui/button'
import type { DetectedService, Finding, Report } from '@/lib/api/schemas'
import { DockerfilesView } from './dockerfiles-view'

const METHOD_LABEL = {
  container: 'Containers, on AWS Fargate behind CloudFront or on your own server',
  static_site: 'A static site: files in a bucket behind CloudFront, or on your own server',
  serverless: 'Serverless functions',
  unsupported: 'Not deployable yet'
} as const

const STORE_LABEL: Record<string, string> = {
  postgresql: 'PostgreSQL',
  mysql: 'MySQL',
  mariadb: 'MariaDB',
  mongodb: 'MongoDB',
  redis: 'Redis',
  kafka: 'Kafka',
  rabbitmq: 'RabbitMQ',
  elasticsearch: 'Elasticsearch / OpenSearch',
  sqlite: 'SQLite',
  memcached: 'Memcached',
  minio: 'MinIO',
  nats: 'NATS',
  cassandra: 'Cassandra',
  s3: 'S3',
  sqs: 'SQS',
  dynamodb: 'DynamoDB'
}

const SEVERITY = {
  BLOCKER: { word: 'Stops the deployment', Icon: OctagonX, tone: 'text-destructive' },
  WARNING: { word: 'Warning', Icon: AlertTriangle, tone: 'text-warning' },
  INFO: { word: 'Note', Icon: Info, tone: 'text-info' }
}

function FindingList({ findings }: { findings: Finding[] }) {
  return (
    <ul className="divide-y rounded-xl border">
      {findings.map((f, i) => {
        const { word, Icon, tone } = SEVERITY[f.severity]
        return (
          <li key={`${f.code}-${i}`} className="flex gap-3 px-4 py-3 text-sm">
            <Icon className={`mt-0.5 size-4 shrink-0 ${tone}`} aria-hidden />
            <div className="min-w-0 space-y-1">
              <p>
                <span className="sr-only">{word}: </span>
                {f.message}
              </p>
              {f.suggested_action ? <p className="text-muted-foreground">{f.suggested_action}</p> : null}
              {f.evidence.length ? (
                <p className="font-mono text-xs break-all text-muted-foreground">
                  {f.evidence.map((e) => `${e.file_path}${e.line_start ? `:${e.line_start}` : ''}`).join(', ')}
                </p>
              ) : null}
            </div>
          </li>
        )
      })}
    </ul>
  )
}

function Paged<T>({ items, render, page = 60 }: { items: T[]; render: (item: T, i: number) => React.ReactNode; page?: number }) {
  const [shown, setShown] = useState(page)
  return (
    <>
      <ul className="columns-1 gap-6 font-mono text-xs sm:columns-2 lg:columns-3">{items.slice(0, shown).map(render)}</ul>
      {items.length > shown ? (
        <Button type="button" variant="outline" size="sm" className="mt-2" onClick={() => setShown((n) => n + page * 4)}>
          Show {Math.min(page * 4, items.length - shown)} more
        </Button>
      ) : null}
    </>
  )
}

function dockerfileSource(service: DetectedService, report: Report): string {
  if (service.has_dockerfile) return 'in the repository'
  return report.dockerfiles.some((d) => d.service === service.name) ? 'written by CloudPilot' : 'missing'
}

const code = (text: string | number | null) =>
  text === null ? (
    <span className="text-muted-foreground">—</span>
  ) : (
    <code dir="ltr" className="font-mono text-[0.8125rem] break-all">
      {text}
    </code>
  )

export function ReportView({ report }: { report: Report }) {
  const rec = report.recommendation
  const runtimeDeps = report.dependencies.filter((d) => !d.dev_only)
  const Mark = rec?.automated_by_cloudpilot ? Check : X
  return (
    <div className="space-y-8">
      <Section id="summary" title="What we found">
        <div className="space-y-3">
          <p className="max-w-prose text-base">{report.summary}</p>
          {rec ? (
            <div className="rounded-xl border p-4">
              <p className="font-medium">{METHOD_LABEL[rec.method]}</p>
              <p className="mt-1 flex items-center gap-1.5 text-sm">
                <Mark className={rec.automated_by_cloudpilot ? 'size-4 text-success' : 'size-4 text-warning'} aria-hidden />
                {rec.automated_by_cloudpilot
                  ? 'CloudPilot can deploy this automatically.'
                  : 'CloudPilot cannot deploy this automatically yet.'}
              </p>
              <p className="mt-2 max-w-prose text-sm text-muted-foreground">{rec.reasoning}</p>
            </div>
          ) : null}
          <p className="text-xs text-muted-foreground">
            {report.meta.files_scanned} files read, {report.meta.files_skipped} skipped because they are binary, generated or say
            nothing about running it.{report.meta.truncated ? ' The limit was reached, so something may be missing.' : ''}{' '}
            {report.meta.model ? `With the language model ${report.meta.model}.` : 'By fixed rules, without a language model.'}
          </p>
        </div>
      </Section>

      {report.blockers.length ? (
        <Section id="blockers" title="Stops the deployment" aside={String(report.blockers.length)}>
          <FindingList findings={report.blockers} />
        </Section>
      ) : null}

      <Section id="services" title="Services" aside={String(report.services.length)}>
        <DataTable
          caption="Detected services"
          rows={report.services}
          rowKey={(s) => s.name}
          wide
          empty={<p className="text-sm text-muted-foreground">Nothing that can run was found.</p>}
          columns={[
            { id: 'name', header: 'Name', lead: true, cell: (s) => <span className="font-medium">{s.name}</span> },
            { id: 'path', header: 'Folder', cell: (s) => code(s.path) },
            {
              id: 'stack',
              header: 'Written in',
              cell: (s) => (
                <>
                  {[s.language, s.framework].filter(Boolean).join(', ') || '—'}
                  <span className="block text-xs text-muted-foreground">{s.service_type.replaceAll('_', ' ')}</span>
                </>
              )
            },
            {
              id: 'port',
              header: 'Port',
              cell: (s) => (
                <>
                  {code(s.port)}
                  {typeof s.metadata.port_source === 'string' ? (
                    <span className="block text-xs text-muted-foreground">{s.metadata.port_source}</span>
                  ) : null}
                </>
              )
            },
            { id: 'health', header: 'Health check', cell: (s) => code(s.health_endpoint) },
            { id: 'docker', header: 'Dockerfile', cell: (s) => dockerfileSource(s, report) }
          ]}
        />
      </Section>

      {report.dockerfiles.length ? (
        <Section id="dockerfiles" title="Dockerfiles written by CloudPilot">
          <p className="text-sm text-muted-foreground">
            These services have none. A Dockerfile that you add to the repository is always used instead.
          </p>
          <DockerfilesView items={report.dockerfiles} />
        </Section>
      ) : null}

      {report.unsupported.length ? (
        <Section id="unsupported" title="Not supported">
          <ul className="space-y-1 text-sm">
            {report.unsupported.map((u) => (
              <li key={u.name}>
                <span className="font-medium">{u.name}</span>: {u.reason}
              </li>
            ))}
          </ul>
        </Section>
      ) : null}

      <Section id="data" title="Data">
        {report.data_stores.length === 0 ? (
          <p className="text-sm text-muted-foreground">It uses no database, cache or queue.</p>
        ) : (
          <ul className="divide-y rounded-xl border">
            {report.data_stores.map((d) => (
              <li key={d.engine} className="flex flex-wrap items-baseline gap-x-3 px-4 py-2.5 text-sm">
                <span className="font-medium">{STORE_LABEL[d.engine] ?? d.engine}</span>
                <span className="text-xs break-all text-muted-foreground">from {d.inferred_from}</span>
              </li>
            ))}
          </ul>
        )}
      </Section>

      <div className="divide-y border-y">
        {report.warnings.length ? (
          <Disclosure title="Warnings and notes" count={report.warnings.length} className="py-1">
            <FindingList findings={report.warnings} />
          </Disclosure>
        ) : null}
        <Disclosure title="Variables it reads" count={report.env_vars.length} className="py-1">
          <p className="mb-2 text-xs text-muted-foreground">Names only. We never read or store their values.</p>
          <Paged
            items={report.env_vars}
            render={(e) => (
              <li key={e.name} className="py-0.5 break-all">
                {e.name}
              </li>
            )}
          />
        </Disclosure>
        <Disclosure title="Languages, frameworks and packages" count={runtimeDeps.length} className="py-1">
          <p className="text-sm">
            {report.languages.map((l) => `${l.name} ${l.share_percent ?? '?'}%`).join(', ') || 'No source languages found.'}
          </p>
          <p className="mb-2 text-sm">
            {report.frameworks.map((f) => (f.version ? `${f.name} ${f.version}` : f.name)).join(', ') || 'No frameworks found.'}
          </p>
          <Paged
            items={runtimeDeps}
            render={(d, i) => (
              <li key={`${d.ecosystem}-${d.name}-${i}`} className="py-0.5 break-all">
                {d.name} <span className="text-muted-foreground">({d.ecosystem})</span>
              </li>
            )}
          />
        </Disclosure>
      </div>
    </div>
  )
}
