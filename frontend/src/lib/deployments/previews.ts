import type { Preview, PreviewRule, WorkingHours } from '@/lib/api/schemas'
import type { Tone } from './status'

export const PREVIEW: Record<Preview['status'], { label: string; tone: Tone; moving?: boolean }> = {
  preparing: { label: 'Being prepared', tone: 'info', moving: true },
  running: { label: 'Live', tone: 'ok' },
  waits: { label: 'Waits for approval', tone: 'warn' },
  failed: { label: 'Did not work', tone: 'bad' },
  ending: { label: 'Being removed', tone: 'muted', moving: true }
}

export const PREVIEW_NAMES: Record<keyof PreviewRule, string> = {
  on: 'copies for pull requests',
  branch: 'branch',
  label: 'label',
  most: 'how many',
  days: 'how long',
  monthly_budget_usd: 'budget',
  with_secrets: 'secrets'
}

export const HOURS_NAMES: Record<keyof WorkingHours, string> = {
  on: 'working hours',
  timezone: 'time zone',
  days: 'days',
  start: 'start',
  end: 'end',
  database: 'database'
}

/** The names of what differs, for people. */
export function changedParts<T extends object>(names: Record<keyof T, string>, saved: T, wanted: T): string[] {
  return (Object.keys(names) as (keyof T)[])
    .filter((name) => JSON.stringify(saved[name]) !== JSON.stringify(wanted[name]))
    .map((name) => names[name])
}

/** The step for a workflow, as it can be pasted. `<commit>` stays for the person to choose. */
export function workflowStep(reference: string, apiUrl: string): string {
  return `deploy:
  needs: test
  runs-on: ubuntu-latest
  permissions:
    id-token: write # GitHub signs who this job is; no key is stored
    contents: read
  steps:
    - uses: cloudcopolit/ai-cloud-deployment-platform/actions/deploy@<commit>
      with:
        environment: ${reference}
        version: <version>
        api-url: ${apiUrl}
`
}

/** The same for GitLab. It writes what it signed into the variable, and the program finds it there. */
export function gitlabJob(reference: string, apiUrl: string): string {
  return `deploy:
  needs: [test]
  image: alpine:3.22
  rules:
    - if: $CI_COMMIT_BRANCH == $CI_DEFAULT_BRANCH
  id_tokens:
    CLOUDPILOT_ID_TOKEN: # GitLab signs who this job is; no key is stored
      aud: ${apiUrl}
  variables:
    CLOUDPILOT_API_URL: ${apiUrl}
    PROGRAM: https://github.com/cloudcopolit/ai-cloud-deployment-platform/releases/download/programs-v<version>/cloudpilot_<version>_linux_amd64.tar.gz
    SHA256: <its line in checksums.txt of that release>
  script:
    - wget -qO cloudpilot.tar.gz "$PROGRAM"
    - echo "$SHA256  cloudpilot.tar.gz" | sha256sum -c -
    - tar -xzf cloudpilot.tar.gz cloudpilot
    - ./cloudpilot deploy ${reference} --commit "$CI_COMMIT_SHA"
`
}

const DAYS = ['', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
export const WEEK = [1, 2, 3, 4, 5, 6, 7].map((day) => ({ day, name: DAYS[day] ?? '' }))

/** Working days where somebody lives, as a start. */
export const usualDays = (timezone: string): number[] =>
  /^(Africa\/(Cairo|Tripoli|Algiers|Khartoum)|Asia\/(Riyadh|Kuwait|Qatar|Bahrain|Amman|Baghdad|Muscat))$/.test(timezone)
    ? [1, 2, 3, 4, 7]
    : [1, 2, 3, 4, 5]
