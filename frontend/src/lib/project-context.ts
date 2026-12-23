import type { ApiResult } from '@/lib/api/result'
import { ProjectSchema, TeamSchema, type Project } from '@/lib/api/schemas'
import { apiGet } from '@/lib/api/server'

export type ProjectContext = { project: Project; canAdmin: boolean; isOwner: boolean }

/** The project and what the signed-in person may do in it. */
export async function projectContext(projectId: string): Promise<ApiResult<ProjectContext>> {
  const [project, teams] = await Promise.all([
    apiGet(`/projects/${projectId}`, ProjectSchema),
    apiGet('/teams', TeamSchema.array())
  ])
  if (!project.ok) return project
  const role = teams.ok ? teams.data.find((team) => team.id === project.data.team_id)?.role : undefined
  return {
    ok: true,
    data: { project: project.data, canAdmin: role === 'OWNER' || role === 'ADMIN', isOwner: role === 'OWNER' }
  }
}
