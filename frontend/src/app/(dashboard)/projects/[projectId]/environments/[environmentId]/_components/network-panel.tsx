'use client'

import { Panel } from '@/components/deployments/panel'
import type { Environment, EnvironmentSettings } from '@/lib/api/schemas'

type Network = EnvironmentSettings['network']

const CHOICES: { value: Network; title: string; text: string }[] = [
  {
    value: 'shared',
    title: 'Shared with other environments of this AWS account',
    text: 'Ready in minutes, and one load balancer is paid for all. Each environment keeps its own firewalls, database, secrets and address.'
  },
  {
    value: 'own',
    title: 'Its own',
    text: 'Nothing is shared. The first deployment takes about 15 minutes, and the load balancer costs about $19 a month.'
  }
]

/** In whose network an environment lives. It is decided once: moving would mean making everything again. */
export function NetworkPanel({
  environment: e,
  value,
  sharesWith,
  disabled,
  onChange
}: {
  environment: Environment
  value: Network
  sharesWith: string | null
  disabled: boolean
  onChange: (value: Network) => void
}) {
  if (e.has_infrastructure || e.preview)
    return (
      <Panel title="Network">
        <p className="text-sm">
          {e.lives_with
            ? `It lives in the network of ${e.lives_with}.`
            : e.guests.length
              ? `Its own. Others live in it: ${e.guests.join(', ')}.`
              : 'Its own.'}{' '}
          <span className="text-muted-foreground">This was decided at the first deployment.</span>
        </p>
      </Panel>
    )
  return (
    <Panel title="Network">
      <div role="radiogroup" aria-label="Network" className="space-y-3 text-sm">
        {CHOICES.map((choice) => (
          <label key={choice.value} className="flex items-start gap-2.5">
            <input
              type="radio"
              name="network"
              className="mt-0.5 size-4 shrink-0 accent-primary"
              checked={value === choice.value}
              disabled={disabled}
              onChange={() => onChange(choice.value)}
            />
            <span>
              {choice.title}
              <span className="block text-muted-foreground">{choice.text}</span>
            </span>
          </label>
        ))}
      </div>
      {value === 'shared' ? (
        <p className="text-sm text-muted-foreground">
          {sharesWith
            ? `It will move in with ${sharesWith}.`
            : 'It will be the first in this account: it makes a network, and the next ones move in.'}{' '}
          The choice is made once, at the first deployment.
        </p>
      ) : null}
    </Panel>
  )
}
