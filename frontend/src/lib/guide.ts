/** Pages of the guide, in reading order. The texts are in backend/app/knowledge/guide. */
export const GUIDE_PAGES = [
  'start',
  'analysis',
  'design',
  'aws',
  'servers',
  'environments',
  'variables',
  'deploying',
  'delivery',
  'watching',
  'alerts',
  'assistant',
  'apps',
  'billing',
  'domains',
  'team',
  'cli',
  'problems'
] as const

/** Where the guide explains an error code; every code a customer can meet is there. */
export function explanationOf(code: string): string {
  return `/guide/problems#${code}`
}
