import type { ApiResult } from '@/lib/api/result'
import { ProjectSchema, type Project } from '@/lib/api/schemas'
import { apiGet } from '@/lib/api/server'
import { may } from '@/lib/permissions'

/** `canAdmin`: projects and environments; `canDeploy`: ask for a plan. One environment can differ. */
export type ProjectContext = { project: Project; canAdmin: boolean; canDeploy: boolean }

/** The project and what the signed-in person may do in it. */
export async function projectContext(projectId: string): Promise<ApiResult<ProjectContext>> {
  const project = await apiGet(`/projects/${projectId}`, ProjectSchema)
  if (!project.ok) return project
  const { data } = project
  return { ok: true, data: { project: data, canAdmin: may(data, 'environments'), canDeploy: may(data, 'deploy') } }
}
