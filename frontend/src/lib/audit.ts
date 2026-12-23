/** "DEPLOYMENT_APPROVED" as people say it. */
export function actionText(action: string): string {
  const text = action.toLowerCase().replaceAll('_', ' ').replace(/\b(api|aws)\b/g, (word) => word.toUpperCase())
  return text.charAt(0).toUpperCase() + text.slice(1)
}

function valueText(value: unknown): string {
  if (Array.isArray(value)) return value.map(valueText).join(', ')
  if (value !== null && typeof value === 'object') return detailText(value as Record<string, unknown>)
  return String(value)
}

/** The details of an entry in one line, without what is empty. */
export function detailText(details: Record<string, unknown>): string {
  return Object.entries(details)
    .filter(([, value]) => value !== null && value !== '' && !(Array.isArray(value) && value.length === 0))
    .map(([name, value]) => `${name.replaceAll('_', ' ')}: ${valueText(value)}`)
    .join(' · ')
}
