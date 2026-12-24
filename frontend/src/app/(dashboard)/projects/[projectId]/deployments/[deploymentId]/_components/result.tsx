import Link from 'next/link'
import { Check, ExternalLink, X } from 'lucide-react'

import { OwnAddresses } from '@/components/deployments/own-addresses'
import { Section } from '@/components/app/section'
import { Time } from '@/components/app/time'
import type { Deployment } from '@/lib/api/schemas'
import { cn } from '@/lib/utils'

/** The address, as soon as visitors get this release. */
export function Live({ deployment: d }: { deployment: Deployment }) {
  if (!d.url) return null
  return (
    <section aria-label="Address" className="space-y-1 rounded-xl border border-success/60 p-4">
      <p className="font-semibold">Your application is live</p>
      <a
        href={d.url}
        target="_blank"
        rel="noreferrer"
        dir="ltr"
        className="inline-flex min-h-6 items-center gap-1.5 font-mono text-sm break-all text-primary underline-offset-4 hover:underline"
      >
        {d.url} <ExternalLink className="size-3.5 shrink-0" aria-hidden />
      </a>
      <OwnAddresses addresses={d.addresses} />
      <p className="text-sm text-muted-foreground">
        Its logs, size, variables and domain are on{' '}
        <Link href={`/projects/${d.project_id}/environments/${d.environment.id}`} className="underline underline-offset-4">
          the page of {d.environment.name}
        </Link>
        .
      </p>
    </section>
  )
}

/** Destroying ends with a proof, not with a hope. */
export function DestroyProof({ deployment: d }: { deployment: Deployment }) {
  const proof = d.destroy_check
  if (!proof) return null
  const Mark = proof.clean ? Check : X
  return (
    <Section
      id="proof"
      title="Proof that nothing is left"
      aside={proof.checked_at ? <Time at={proof.checked_at} show="exact" /> : null}
    >
      <div className={cn('space-y-3 rounded-xl border p-4 text-sm', proof.clean ? 'border-success/60' : 'border-destructive/60')}>
        <p className="flex gap-2">
          <Mark className={cn('mt-0.5 size-4 shrink-0', proof.clean ? 'text-success' : 'text-destructive')} aria-hidden />
          <span>
            {proof.clean
              ? 'Nothing is left.'
              : `${proof.remaining.length} ${proof.remaining.length === 1 ? 'resource is' : 'resources are'} still there.`}{' '}
            <span className="text-muted-foreground">
              We asked {d.server_name ?? 'AWS'} for everything marked with this environment.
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
            <p>Kept because you asked for it, or because it is free:</p>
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
  if (!d.sessions.length && !d.resources.length) return null
  return (
    <div className="grid gap-6 text-sm lg:grid-cols-2">
      {d.sessions.length ? (
        <div className="space-y-2">
          <h3 className="font-medium">CloudTrail shows our work under these names</h3>
          <ul className="space-y-1 font-mono text-xs break-all">
            {d.sessions.map((session) => (
              <li key={session.session_name}>{session.session_name}</li>
            ))}
          </ul>
        </div>
      ) : null}
      {d.resources.length ? (
        <div className="space-y-2">
          <h3 className="font-medium">{d.server_name ? `On ${d.server_name}` : 'Resources in your AWS account'}</h3>
          <ul tabIndex={0} aria-label="Resources" className="max-h-60 space-y-1 overflow-y-auto font-mono text-xs break-all">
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
