/** "DEPLOYMENT_RETRIED" as people say it. */
export function words(code: string): string {
  const text = code.toLowerCase().replaceAll('_', ' ')
  return text.charAt(0).toUpperCase() + text.slice(1)
}

export const count = new Intl.NumberFormat('en-US')

export const LIMITS: Record<string, string> = {
  max_projects: 'Projects',
  max_environments: 'Environments of a project',
  ai_runs: 'Analyses with AI, a month'
}

/** 95 -> "1 min", 7300 -> "2 h" */
export function age(seconds: number): string {
  if (seconds < 60) return `${seconds} s`
  if (seconds < 3600) return `${Math.floor(seconds / 60)} min`
  if (seconds < 48 * 3600) return `${Math.floor(seconds / 3600)} h`
  return `${Math.floor(seconds / 86400)} days`
}
