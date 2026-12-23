import { describe, expect, it } from 'vitest'

import type { Project } from '@/lib/api/schemas'
import { placesOf } from './places'

const shop = {
  id: 'p1',
  name: 'Bookshop',
  environments: [{ id: 'e1', name: 'live', size: 'production' }]
} as unknown as Project

const words = (path: string) => placesOf(path, [shop]).map((place) => place.label)

describe('where a page is', () => {
  it('names the project and the environment, not their ids', () => {
    expect(words('/projects/p1/environments/e1')).toEqual(['Bookshop', 'Environments', 'live'])
    expect(words('/projects/p1/deployments/d1')).toEqual(['Bookshop', 'Deployments', 'One deployment'])
    expect(words('/projects/p1/repositories/r1/analyses/a1')).toEqual(['Bookshop', 'Repository', 'Analysis'])
    expect(words('/projects/p1/architectures/a1/versions/3')).toEqual(['Bookshop', 'Design, version 3'])
  })

  it('names the client of a team, and the report below it', () => {
    expect(words('/team/t1/clients/c1')).toEqual(['Members and access', 'Clients', 'Client'])
    expect(words('/team/t1/clients/c1/report')).toEqual(['Members and access', 'Clients', 'Client', 'Report'])
    expect(words('/projects/p1/handover')).toEqual(['Bookshop', 'Handover'])
  })

  it('leads up, and the last place is no link', () => {
    const places = placesOf('/projects/p1/repositories/r1/analyses/a1', [shop])
    expect(places.map((place) => place.href)).toEqual(['/projects/p1', '/projects/p1/repositories/r1', undefined])
    expect(placesOf('/projects/p1', [shop])).toEqual([{ label: 'Bookshop', href: undefined }])
  })

  it('stays quiet about what it does not know', () => {
    expect(words('/projects/other/environments/x')).toEqual(['Project', 'Environments', 'Environment'])
    expect(words('/dashboard')).toEqual(['Overview'])
    expect(words('/something')).toEqual([])
  })
})
