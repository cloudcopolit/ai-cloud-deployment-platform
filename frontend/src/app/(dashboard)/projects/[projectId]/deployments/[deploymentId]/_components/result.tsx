import Link from '@/components/app/link'
import { Check, ExternalLink, X } from 'lucide-react'

import { OwnAddresses } from '@/components/deployments/own-addresses'
import { Section } from '@/components/app/section'
import { Time } from '@/components/app/time'
import type { Deployment } from '@/lib/api/schemas'
import { cn } from '@/lib/utils'
import { useText } from '#text'

/** The address, as soon as visitors get this release. */
export function Live({ deployment: d }: { deployment: Deployment }) {
  const t = useText()
  if (!d.url) return null
  return (
    <section aria-label={t('Address')} className="space-y-1 rounded-xl border border-success/60 p-4">
      <p className="font-semibold">{t('Your application is live')}</p>
      <a
        href={d.url}
        target="_blank"
        rel="noreferrer"
        dir="ltr"
        className="inline-flex min-h-6 items-center gap-1.5 font-mono text-sm break-all text-info underline-offset-4 hover:underline"
      >
        {d.url} <ExternalLink className="size-3.5 shrink-0" aria-hidden />
      </a>
      <OwnAddresses addresses={d.addresses} />
      <p className="text-sm text-muted-foreground">
        {t.rich('Its logs, size, variables and domain are on {page}.', {
          page: (
            <Link href={`/projects/${d.project_id}/environments/${d.environment.id}`} className="underline underline-offset-4">
              {t('the page of {environment}', { environment: d.environment.name })}
            </Link>
          )
        })}
      </p>
    </section>
  )
}

/** Destroying ends with a proof, not with a hope. */
export function DestroyProof({ deployment: d }: { deployment: Deployment }) {
  const t = useText()
  const proof = d.destroy_check
  if (!proof) return null
  const Mark = proof.clean ? Check : X
  return (
    <Section
      id="proof"
      title={t('Proof that nothing is left')}
      aside={proof.checked_at ? <Time at={proof.checked_at} show="exact" /> : null}
    >
      <div className={cn('space-y-3 rounded-xl border p-4 text-sm', proof.clean ? 'border-success/60' : 'border-destructive/60')}>
        <p className="flex gap-2">
          <Mark className={cn('mt-0.5 size-4 shrink-0', proof.clean ? 'text-success' : 'text-destructive')} aria-hidden />
          <span>
            {proof.clean
              ? t('Nothing is left.')
              : proof.remaining.length === 1
                ? t('1 resource is still there.')
                : t('{count} resources are still there.', { count: proof.remaining.length })}{' '}
            <span className="text-muted-foreground">
              {t('We asked {place} for everything marked with this environment.', { place: d.server_name ?? 'AWS' })}
            </span>
          </span>
        </p>
        {proof.remaining.length ? (
          <ul className="font-mono text-xs break-all">
            {proof.remaining.map((arn) => (
              <li key={arn}>{arn}</li>
            ))}
          </ul>
        ) : null}
        {proof.kept.length ? (
          <div>
            <p>{t('Kept because you asked for it, or because it is free:')}</p>
            <ul className="font-mono text-xs break-all text-muted-foreground">
              {proof.kept.map((arn) => (
                <li key={arn}>{arn}</li>
              ))}
            </ul>
          </div>
        ) : null}
      </div>
    </Section>
  )
}

/** Names to look for in one's own account. */
export function InYourAccount({ deployment: d }: { deployment: Deployment }) {
  const t = useText()
  if (!d.sessions.length && !d.resources.length) return null
  return (
    <div className="grid gap-6 text-sm lg:grid-cols-2">
      {d.sessions.length ? (
        <div className="space-y-2">
          <h3 className="font-medium">{t('CloudTrail shows our work under these names')}</h3>
          <ul className="space-y-1 font-mono text-xs break-all">
            {d.sessions.map((session) => (
              <li key={session.session_name}>{session.session_name}</li>
            ))}
          </ul>
        </div>
      ) : null}
      {d.resources.length ? (
        <div className="space-y-2">
          <h3 className="font-medium">
            {d.server_name ? t('On {place}', { place: d.server_name }) : t('Resources in your AWS account')}
          </h3>
          <ul
            tabIndex={0}
            aria-label={t('Resources')}
            dir="ltr"
            className="max-h-60 space-y-1 overflow-y-auto font-mono text-xs break-all"
          >
            {d.resources.map((resource) => (
              <li key={resource.id} className={cn(resource.status === 'DESTROYED' && 'text-muted-foreground line-through')}>
                {resource.resource_name}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </div>
  )
}
