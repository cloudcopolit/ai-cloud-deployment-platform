import type { PlanComponent } from '@/lib/api/schemas'
import type { Plain } from '@/lib/text/say'
import { describe, type Edge } from './catalog'

export type Column = { title: Plain; items: PlanComponent[] }

const list = (value: unknown): string[] => (Array.isArray(value) ? value.map(String) : [])

/** Whom a container speaks to: the others by their names, and the data it uses. */
export function callsOf(component: PlanComponent, components: PlanComponent[]): string[] {
  const data = new Set(components.filter((c) => ['data', 'regional'].includes(describe(c).zone)).map((c) => c.id))
  const shared = new Set(['names', 'secrets', 'registry', 'logs'])
  const uses = component.depends_on.filter((id) => data.has(id) && !shared.has(id))
  return [...new Set([...list(component.config.calls), ...uses])]
}

/**
 * Columns from the visitors to the data. A container stands one step behind the first that calls
 * it; what nobody calls (a worker, a job) stands with those that work on their own.
 */
export function columnsOf(components: PlanComponent[]): Column[] {
  const containers = components.filter((c) => c.type === 'ecs_service')
  const byId = new Map(containers.map((c) => [c.id, c]))
  const depth = new Map<string, number>()
  let front = containers.filter((c) => c.config.path != null)
  front.forEach((c) => depth.set(c.id, 0))
  for (let step = 1; front.length; step++) {
    const next: PlanComponent[] = []
    for (const id of front.flatMap((c) => list(c.config.calls))) {
      const other = byId.get(id)
      if (!other || depth.has(id) || other.config.role === 'store') continue
      depth.set(id, Math.min(step, 2)) // further back it is a crowd all the same
      next.push(other)
    }
    front = next
  }
  const at = (n: number) => containers.filter((c) => depth.get(c.id) === n)
  const alone = containers.filter((c) => !depth.has(c.id) && c.config.role !== 'store')
  const stores = containers.filter((c) => c.config.role === 'store')
  const data = components.filter((c) => describe(c).zone === 'data')
  const all: Column[] = [
    { title: 'Open to visitors', items: at(0) },
    { title: 'Called by them', items: at(1) },
    { title: 'Further inside', items: at(2) },
    { title: 'On their own', items: alone },
    { title: 'Data', items: [...stores, ...data] }
  ]
  return all.filter((column) => column.items.length)
}

export function linksOf(components: PlanComponent[]): Edge[] {
  const known = new Set(components.map((c) => c.id))
  return components
    .filter((c) => c.type === 'ecs_service')
    .flatMap((c) =>
      callsOf(c, components)
        .filter((to) => known.has(to) && to !== c.id)
        .map((to): Edge => ({ from: c.id, to, kind: 'request' }))
    )
}
