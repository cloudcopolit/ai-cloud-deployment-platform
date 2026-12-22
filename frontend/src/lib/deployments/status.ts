export type Tone = 'info' | 'ok' | 'warn' | 'bad' | 'muted'

/** What a deployment status means, in one sentence a customer understands. */
export const DEPLOYMENT_STATUS: Record<string, { label: string; sentence: string; tone: Tone }> = {
  SOURCE_QUEUED: { label: 'Starting', sentence: 'Waiting to fetch the source from GitHub.', tone: 'info' },
  FETCHING_SOURCE: { label: 'Fetching source', sentence: 'Fetching this commit from GitHub.', tone: 'info' },
  QUEUED: { label: 'Queued', sentence: 'Waiting for the deploy runner.', tone: 'info' },
  BUILDING: { label: 'Building', sentence: 'Building the image in your AWS account.', tone: 'info' },
  PLANNING: { label: 'Planning', sentence: 'Working out exactly what will change in your account.', tone: 'info' },
  AWAITING_APPROVAL: {
    label: 'Waiting for approval',
    sentence: 'The plan is ready. Nothing changes until an admin or owner approves it.',
    tone: 'warn'
  },
  BLOCKED: { label: 'Blocked', sentence: 'The plan breaks a rule, so it cannot be approved.', tone: 'bad' },
  APPLY_QUEUED: { label: 'Approved', sentence: 'Approved. Waiting for the deploy runner.', tone: 'info' },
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
  CANCELLED: { label: 'Cancelled', sentence: 'Stopped before anything changed in AWS.', tone: 'muted' },
  DESTROY_QUEUED: { label: 'Destroying', sentence: 'Waiting for the deploy runner to destroy the environment.', tone: 'info' },
  DESTROYING: { label: 'Destroying', sentence: 'Deleting everything this environment has in AWS.', tone: 'info' },
  DESTROYED: { label: 'Destroyed', sentence: 'Everything was deleted, and AWS confirmed that nothing is left.', tone: 'muted' },
  DESTROY_FAILED: { label: 'Destroy incomplete', sentence: 'Some resources are still there. Destroy again to retry.', tone: 'bad' }
}

export function deploymentStatus(status: string): { label: string; sentence: string; tone: Tone } {
  return DEPLOYMENT_STATUS[status] ?? { label: status, sentence: '', tone: 'muted' }
}

type StepCopy = { title: string; icon: `ui-${string}` }

export const STEP_COPY: Record<string, StepCopy> = {
  SOURCE: { title: 'Fetch the source', icon: 'ui-git-branch' },
  BUILD: { title: 'Build the image', icon: 'ui-box' },
  PLAN: { title: 'Plan the changes', icon: 'ui-file-code' },
  POLICY_CHECK: { title: 'Check the rules and the price', icon: 'ui-shield-check' },
  APPROVAL: { title: 'Approval of this exact plan', icon: 'ui-user-check' },
  APPLY: { title: 'Change the infrastructure', icon: 'ui-rocket' },
  RELEASE: { title: 'Run the release command', icon: 'ui-terminal' },
  ROLLOUT: { title: 'Replace the running version', icon: 'ui-refresh' },
  HEALTH_CHECK: { title: 'Open the application', icon: 'ui-globe' },
  DESTROY: { title: 'Destroy', icon: 'ui-trash' },
  VERIFY_CLEAN: { title: 'Prove that nothing is left', icon: 'ui-search' }
}

const DESTROY_STEPS = new Set(['DESTROY', 'VERIFY_CLEAN'])

/** Destroy steps belong to a deployment only once somebody asked for them. */
export function visibleSteps<T extends { step_type: string; status: string }>(steps: T[]): T[] {
  const destroying = steps.some((s) => DESTROY_STEPS.has(s.step_type) && s.status !== 'QUEUED' && s.status !== 'SKIPPED')
  return destroying ? steps : steps.filter((s) => !DESTROY_STEPS.has(s.step_type))
}
