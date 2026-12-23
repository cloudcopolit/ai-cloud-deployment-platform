// Shared by the page (server) and the tabs (browser).
export const TABS = ['overview', 'logs', 'metrics', 'alerts', 'delivery', 'variables', 'settings', 'domain'] as const
export type TabName = (typeof TABS)[number]
export const PREVIEW_TABS: readonly TabName[] = ['overview', 'logs', 'metrics']

export function tabFrom(value: string | undefined): TabName {
  return TABS.find((tab) => tab === value) ?? 'overview'
}
