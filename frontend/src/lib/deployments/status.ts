import type { Plain } from '@/lib/text/say'

/* Every page needs these words. What a step did needs the names of all resources: steps.ts. */

export type Tone = 'info' | 'ok' | 'warn' | 'bad' | 'muted'

/** What a deployment status means, in one sentence a customer understands. */
export const DEPLOYMENT_STATUS: Record<string, { label: Plain; sentence: Plain; tone: Tone }> = {
  SOURCE_QUEUED: { label: 'Starting', sentence: 'Waiting to fetch the source.', tone: 'info' },
  FETCHING_SOURCE: { label: 'Fetching source', sentence: 'Fetching this commit from its repository.', tone: 'info' },
  QUEUED: { label: 'Queued', sentence: 'Waiting for the deploy runner.', tone: 'info' },
  BUILDING: { label: 'Building', sentence: 'Building this commit where it will run.', tone: 'info' },
  PLANNING: { label: 'Planning', sentence: 'Working out exactly what will change.', tone: 'info' },
  AWAITING_APPROVAL: {
    label: 'Waiting for approval',
    sentence: 'The plan is ready. Nothing changes until somebody approves it.',
    tone: 'warn'
  },
  BLOCKED: { label: 'Blocked', sentence: 'The plan breaks a rule, so it cannot be approved.', tone: 'bad' },
  APPLY_QUEUED: { label: 'Approved', sentence: 'Approved. Waiting for the deploy runner.', tone: 'info' },
  SERVER_QUEUED: {
    label: 'Waiting for the server',
    sentence: 'Approved and signed. The server fetches it in a moment.',
    tone: 'info'
  },
  APPLYING: {
    label: 'Deploying',
    sentence: 'Applying the approved plan. The first deployment of an environment takes the longest.',
    tone: 'info'
  },
  VERIFY_QUEUED: { label: 'Checking', sentence: 'The new version is running. Checking it from outside next.', tone: 'info' },
  VERIFYING: { label: 'Checking', sentence: 'Opening the application like a visitor would.', tone: 'info' },
  SUCCESS: { label: 'Succeeded', sentence: 'Deployed, and the application answers.', tone: 'ok' },
  FAILED: { label: 'Failed', sentence: 'The deployment stopped; the failed step says why.', tone: 'bad' },
  TIMED_OUT: {
    label: 'Timed out',
    sentence: 'The process stopped responding. Deploy again to continue, or destroy the environment.',
    tone: 'bad'
  },
  CANCELLED: { label: 'Cancelled', sentence: 'Stopped before anything changed.', tone: 'muted' },
  DESTROY_QUEUED: { label: 'Destroying', sentence: 'Waiting for the deploy runner to destroy the environment.', tone: 'info' },
  DESTROYING: { label: 'Destroying', sentence: 'Deleting everything this environment has.', tone: 'info' },
  DESTROYED: { label: 'Destroyed', sentence: 'Everything was deleted, and a check found that nothing is left.', tone: 'muted' },
  DESTROY_FAILED: {
    label: 'Destroy incomplete',
    sentence: 'Some resources are still there. Destroy again to retry.',
    tone: 'bad'
  }
}

export function deploymentStatus(status: string): { label: Plain; sentence: Plain | null; tone: Tone } {
  // a status this release does not know yet is shown as it came
  return DEPLOYMENT_STATUS[status] ?? { label: status as Plain, sentence: null, tone: 'muted' }
}
