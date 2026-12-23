import { describe, expect, it, vi } from 'vitest'

import type { Project, Team } from '@/lib/api/schemas'
import { ask, blocksOf, examplesFor, partsOf, subjectOf, takeQuestions } from './assistant'

const team = (id: string, assistant = true) => ({ id, name: `Team ${id}`, assistant }) as Team
const project = { id: 'p1', team_id: 't2', name: 'Shop', environments: [{ id: 'e1', name: 'production' }] } as Project

describe('what a question is about', () => {
  const teams = [team('t1', false), team('t2')]
  const about = (path: string) => subjectOf(path, teams, [project])

  it('is the page somebody looks at', () => {
    expect(about('/projects/p1/environments/e1')).toMatchObject({
      label: 'production of Shop',
      body: { environment_id: 'e1' },
      team: { id: 't2' }
    })
    expect(about('/projects/p1/deployments/d1')).toMatchObject({ body: { deployment_id: 'd1' } })
    expect(about('/projects/p1/deployments/new')).toMatchObject({ body: { team_id: 't2' } })
    expect(about('/projects/p1')).toMatchObject({ label: 'everything of Team t2' })
    expect(about('/team/t1')).toMatchObject({ body: { team_id: 't1' } })
  })

  it('is a team that has the assistant when the page belongs to none', () => {
    expect(about('/dashboard')?.team.id).toBe('t2')
    expect(subjectOf('/dashboard', [], [])).toBeNull()
  })

  it('has examples for every kind', () => {
    for (const path of ['/dashboard', '/projects/p1/environments/e1', '/projects/p1/deployments/d1'])
      expect(examplesFor(about(path)!).length).toBeGreaterThan(1)
  })
})

describe('an answer', () => {
  it('is paragraphs and lists', () => {
    expect(blocksOf('It is full.\n\nDo this:\n- one\n2. two\n\nThen wait.')).toEqual([
      { kind: 'text', text: 'It is full.' },
      { kind: 'text', text: 'Do this:' },
      { kind: 'list', items: ['one', 'two'] },
      { kind: 'text', text: 'Then wait.' }
    ])
  })

  it('shows code and leaves tags as they are written', () => {
    expect(partsOf('Set `PORT` to <b>8080</b>')).toEqual([
      { code: false, text: 'Set ' },
      { code: true, text: 'PORT' },
      { code: false, text: ' to <b>8080</b>' }
    ])
  })
})

it('takes a question of a page only while somebody listens', () => {
  const take = vi.fn()
  ask('Lost')
  const stop = takeQuestions(take)
  ask('What happened?')
  stop()
  ask('Lost again')
  expect(take.mock.calls).toEqual([['What happened?']])
})
