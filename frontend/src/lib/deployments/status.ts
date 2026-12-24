import type { DeployStep } from '@/lib/api/schemas'
import { ENGLISH, type Plain, type Say } from '@/lib/text/say'
import { countsText, resourceName } from './changes'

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

type StepCopy = { title: Plain; icon: `ui-${string}` }

export const STEP_COPY: Record<string, StepCopy> = {
  SOURCE: { title: 'Fetch the source', icon: 'ui-git-branch' },
  BUILD: { title: 'Build the application', icon: 'ui-box' },
  PLAN: { title: 'Plan the changes', icon: 'ui-file-code' },
  POLICY_CHECK: { title: 'Check the rules and the price', icon: 'ui-shield-check' },
  APPROVAL: { title: 'Approval of this exact plan', icon: 'ui-user-check' },
  APPLY: { title: 'Change the infrastructure', icon: 'ui-rocket' },
  RELEASE: { title: 'Run the release command', icon: 'ui-terminal' },
  ROLLOUT: { title: 'Replace the running version', icon: 'ui-refresh' },
  SERVERS: { title: 'Bring it to the other servers', icon: 'ui-server' },
  HEALTH_CHECK: { title: 'Open the application', icon: 'ui-globe' },
  DESTROY: { title: 'Destroy', icon: 'ui-trash' },
  VERIFY_CLEAN: { title: 'Prove that nothing is left', icon: 'ui-search' }
}

/** What the servers next to the main one said about a step, as the API passes it on. */
export function serversOf(step: {
  output_data?: Record<string, unknown> | null
}): { name: string; status: string; note?: string }[] {
  const told = step.output_data?.servers
  if (!told || typeof told !== 'object') return []
  return Object.entries(told as Record<string, { status?: unknown; note?: unknown }>).map(([name, said]) => ({
    name,
    status: String(said.status ?? ''),
    note: typeof said.note === 'string' ? said.note : undefined
  }))
}

/** How often a container ended before it worked. */
export const endedText = (count: number, t: Say = ENGLISH) =>
  count === 1 ? t('ended once') : t('ended {count} times', { count })

/** The containers of a rollout, or those that a release command waits for, and how far each is;
 *  nothing to list for an application of one. */
export function containersOf(
  step: Pick<DeployStep, 'step_type' | 'output_data'>,
  t: Say = ENGLISH
): { name: string; status: string; note?: string }[] {
  const { ready, starting, waiting, trying_again } = step.output_data ?? {}
  const again = (trying_again ?? {}) as Record<string, number>
  const release = step.step_type === 'RELEASE'
  if (!(release || step.step_type === 'ROLLOUT') || !Array.isArray(ready)) return []
  const all = [
    ...listOf(starting).map((name) => ({
      name,
      status: 'RUNNING',
      note: again[name] ? t.list([endedText(again[name], t), t('starts again; its log says why')]) : t('starts')
    })),
    ...listOf(waiting).map((name) => ({ name, status: 'QUEUED', note: t('waits for the others') })),
    ...listOf(ready).map((name) => ({ name, status: 'SUCCESS' }))
  ]
  return all.length > 1 || release ? all : []
}

const DESTROY_STEPS = new Set(['DESTROY', 'VERIFY_CLEAN'])

/** Destroy steps belong to a deployment only once somebody asked for them. */
export function visibleSteps<T extends { step_type: string; status: string }>(steps: T[]): T[] {
  const destroying = steps.some((s) => DESTROY_STEPS.has(s.step_type) && s.status !== 'QUEUED' && s.status !== 'SKIPPED')
  return destroying ? steps : steps.filter((s) => !DESTROY_STEPS.has(s.step_type))
}

const listOf = (value: unknown): string[] => (Array.isArray(value) ? value.map(String) : [])

const words = (phase: string, t: Say): string => t.known(phase.toLowerCase().replaceAll('_', ' '))

/** One short line about what a step produced, next to its title. */
export function stepSummary(step: Pick<DeployStep, 'step_type' | 'status' | 'output_data'>, t: Say = ENGLISH): string | null {
  const out = step.output_data ?? {}
  if (step.step_type === 'BUILD') {
    const [built, reused] = [listOf(out.built), listOf(out.reused)]
    if (reused.length && !built.length) return t('this version was built before')
    if (built.length + reused.length > 1)
      return t.list([...built, ...reused.map((name) => t('{service} (built before)', { service: name }))])
    if (step.status === 'RUNNING' && typeof out.phase === 'string') {
      const phases = Object.entries((out.services ?? {}) as Record<string, string>)
      return phases.length > 1 ? t.list(phases.map(([name, phase]) => `${name}: ${words(phase, t)}`)) : words(out.phase, t)
    }
  }
  if (step.step_type === 'SOURCE' && typeof out.files === 'number') {
    const missing = Object.entries((out.missing_submodules ?? {}) as Record<string, string>)
    return t.list([
      out.files === 1 ? t('1 file') : t('{count} files', { count: out.files }),
      ...missing.map(([path, why]) => t('without the submodule {path}: {why}', { path, why }))
    ])
  }
  if (step.status === 'RUNNING' && typeof out.done === 'number') {
    const far =
      typeof out.of === 'number' && out.of >= out.done
        ? t('{done} of {all} done', { done: out.done, all: out.of })
        : t('{done} done', { done: out.done })
    const names = [...new Set(listOf(out.working_on).map((address) => resourceName(address, t)))].slice(0, 2)
    return names.length ? t('{far}, working on: {names}', { far, names: t.list(names) }) : far
  }
  if (step.step_type === 'APPROVAL' && typeof out.in_advance === 'string') return t.known(out.in_advance)
  if (step.step_type === 'PLAN' && typeof out.add === 'number')
    return countsText(
      {
        removed: Number(out.destroy ?? 0),
        replaced: Number(out.replace ?? 0),
        changed: Number(out.change ?? 0),
        added: out.add
      },
      t
    )
  if (step.step_type === 'RELEASE' && typeof out.command === 'string') return out.command
  if (step.step_type === 'ROLLOUT' && step.status === 'RUNNING' && Array.isArray(out.ready)) {
    const all = out.ready.length + listOf(out.starting).length + listOf(out.waiting).length
    return all > 1 ? t('{done} of {all} ready', { done: out.ready.length, all }) : null
  }
  if (step.step_type === 'ROLLOUT' && typeof out.running === 'number') return t('{count} running', { count: out.running })
  if (typeof out.note === 'string') return t.known(out.note)
  return step.status === 'SKIPPED' ? t('not needed') : null
}
