import type { Host } from '@/lib/api/schemas'

/** What people call the place where a repository lives, and what it calls its own things. */
export const HOSTS: Record<Host, { name: string; jobs: string; change: string }> = {
  GITHUB: { name: 'GitHub', jobs: 'GitHub Actions', change: 'pull request' },
  GITLAB: { name: 'GitLab', jobs: 'GitLab CI', change: 'merge request' }
}

const PART = '[A-Za-z0-9_.][A-Za-z0-9_.-]*'
/** `owner/name` is GitHub; an address may have groups in it. The server knows which hosts there are. */
const REPOSITORY = new RegExp(`^(${PART}/${PART}|(https?://|git@)[A-Za-z0-9.-]+(:\\d+)?[/:]${PART}(/${PART})+(/-/.*)?)/?$`)
export const looksLikeRepository = (address: string) => REPOSITORY.test(address)

/** The page of one line of code at one commit, or null where the host gave no address we can use. */
export function pageOfLine(
  repository: { host: Host; url: string },
  { sha, file, line }: { sha: string; file: string; line?: number | null }
): string | null {
  if (!/^https?:\/\//.test(repository.url)) return null
  const place = file.split('/').map(encodeURIComponent).join('/')
  const between = repository.host === 'GITLAB' ? '/-/blob' : '/blob'
  return `${repository.url.replace(/\/$/, '')}${between}/${encodeURIComponent(sha)}/${place}${line ? `#L${line}` : ''}`
}
