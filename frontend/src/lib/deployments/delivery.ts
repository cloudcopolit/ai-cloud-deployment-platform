import type { Delivery, DeliveryRule } from '@/lib/api/schemas'
import { deploymentStatus, type Tone } from './status'

const STATUS: Record<string, { label: string; tone: Tone }> = {
  CHECKING: { label: 'Waiting for checks', tone: 'info' },
  ANALYZING: { label: 'Reading the code', tone: 'info' },
  READY: { label: 'Starting', tone: 'info' },
  UNDOING: { label: 'Going back', tone: 'warn' },
  SUCCESS: { label: 'Live', tone: 'ok' },
  FAILED: { label: 'Not live', tone: 'bad' },
  BLOCKED: { label: 'Needs you', tone: 'warn' },
  SUPERSEDED: { label: 'Replaced by newer code', tone: 'muted' }
}

/** Where a commit is on its way. While it is a deployment, the deployment says it. */
export function deliveryStatus(delivery: Pick<Delivery, 'status' | 'deployment_status'>): { label: string; tone: Tone } {
  if (delivery.status === 'DEPLOYING' && delivery.deployment_status) return deploymentStatus(delivery.deployment_status)
  return STATUS[delivery.status] ?? { label: delivery.status.toLowerCase(), tone: 'muted' }
}

export const APPROVALS: Record<DeliveryRule['approval'], { title: string; text: string }> = {
  always: {
    title: 'I approve every plan',
    text: 'New code is built and planned by itself, and waits for an admin.'
  },
  new_versions: {
    title: 'New versions go live by themselves',
    text: 'Only when the plan replaces the code and nothing else. Any other change waits for an admin.'
  },
  within_rules: {
    title: 'Everything within the rules goes live by itself',
    text: 'Also changes of size or settings, within the budget. What removes something, or adds a part the code needs now, waits for an admin.'
  }
}

/** "tests, lint" as names, without empty ones and repetitions. */
export function checkNames(text: string): string[] {
  return [...new Set(text.split(',').map((name) => name.trim()).filter(Boolean))]
}
