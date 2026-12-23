import type { Project } from '@/lib/api/schemas'

export type Place = { label: string; href?: string }

const PAGES: Record<string, string> = {
  dashboard: 'Overview',
  agents: 'Agents',
  aws: 'AWS accounts',
  servers: 'Servers',
  account: 'Your account',
  team: 'Members and access'
}

/** Where a page is, from its address: the same words for every page, and nothing to pass around. */
export function placesOf(pathname: string, projects: Project[]): Place[] {
  const [area = '', id, part, item, ...rest] = pathname.split('/').filter(Boolean)
  if (area === 'team' && part) {
    const team = { label: PAGES.team, href: `/team/${id}` }
    if (part === 'clients') {
      const clients = { label: 'Clients', href: `/team/${id}?tab=clients` }
      if (!rest.length) return [team, clients, { label: 'Client' }]
      return [team, clients, { label: 'Client', href: `/team/${id}/clients/${item}` }, { label: 'Report' }]
    }
    if (part !== 'invoices') return [team, { label: 'Close the team' }]
    return [team, { label: 'Billing', href: `/team/${id}?tab=billing` }, { label: 'Invoice' }]
  }
  if (area !== 'projects') return PAGES[area] ? [{ label: PAGES[area] }] : []
  const project = projects.find((one) => one.id === id)
  const home = `/projects/${id}`
  const start: Place[] = [{ label: project?.name ?? 'Project', href: part ? home : undefined }]
  if (part === 'environments') {
    const list = { label: 'Environments', href: item ? `${home}/environments` : undefined }
    if (!item) return [...start, list]
    return [...start, list, { label: project?.environments.find((one) => one.id === item)?.name ?? 'Environment' }]
  }
  if (part === 'deployments') {
    const list = { label: 'Deployments', href: item ? `${home}/deployments` : undefined }
    return item ? [...start, list, { label: item === 'new' ? 'New' : 'One deployment' }] : [...start, list]
  }
  if (part === 'repositories') {
    const repository = { label: 'Repository', href: rest.length ? `${home}/repositories/${item}` : undefined }
    return rest.length ? [...start, repository, { label: 'Analysis' }] : [...start, repository]
  }
  if (part === 'handover') return [...start, { label: 'Handover' }]
  if (part === 'architectures') return [...start, { label: `Design, version ${rest[1] ?? ''}` }]
  return start
}
