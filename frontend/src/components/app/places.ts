import type { Project } from '@/lib/api/schemas'
import { ENGLISH, type Plain, type Say } from '@/lib/text/say'

export type Place = { label: string; href?: string }

const PAGES: Record<string, Plain> = {
  dashboard: 'Overview',
  agents: 'Agents',
  aws: 'AWS accounts',
  servers: 'Servers',
  account: 'Your account',
  team: 'Members and access'
}

/** Where a page is, from its address: the same words for every page, and nothing to pass around. */
export function placesOf(pathname: string, projects: Project[], t: Say = ENGLISH): Place[] {
  const [area = '', id, part, item, ...rest] = pathname.split('/').filter(Boolean)
  if (area === 'team' && part) {
    const team = { label: t(PAGES.team), href: `/team/${id}` }
    if (part === 'clients') {
      const clients = { label: t('Clients'), href: `/team/${id}?tab=clients` }
      if (!rest.length) return [team, clients, { label: t('Client') }]
      return [team, clients, { label: t('Client'), href: `/team/${id}/clients/${item}` }, { label: t('Report') }]
    }
    if (part !== 'invoices') return [team, { label: t('Close the team') }]
    return [team, { label: t('Billing'), href: `/team/${id}?tab=billing` }, { label: t('Invoice') }]
  }
  if (area !== 'projects') return PAGES[area] ? [{ label: t(PAGES[area]) }] : []
  const project = projects.find((one) => one.id === id)
  const home = `/projects/${id}`
  const start: Place[] = [{ label: project?.name ?? t('Project'), href: part ? home : undefined }]
  if (part === 'environments') {
    const list = { label: t('Environments'), href: item ? `${home}/environments` : undefined }
    if (!item) return [...start, list]
    return [...start, list, { label: project?.environments.find((one) => one.id === item)?.name ?? t('Environment') }]
  }
  if (part === 'deployments') {
    const list = { label: t('Deployments'), href: item ? `${home}/deployments` : undefined }
    return item ? [...start, list, { label: item === 'new' ? t('New') : t('One deployment') }] : [...start, list]
  }
  if (part === 'repositories') {
    const repository = { label: t('Repository'), href: rest.length ? `${home}/repositories/${item}` : undefined }
    return rest.length ? [...start, repository, { label: t('Analysis') }] : [...start, repository]
  }
  if (part === 'handover') return [...start, { label: t('Handover') }]
  if (part === 'architectures') return [...start, { label: t('Design, version {version}', { version: rest[1] ?? '' }) }]
  return start
}
