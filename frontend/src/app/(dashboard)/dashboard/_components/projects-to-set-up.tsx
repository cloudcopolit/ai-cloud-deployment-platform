import Link from '@/components/app/link'

import { Section } from '@/components/app/section'
import { Button } from '@/components/ui/button'
import type { Project } from '@/lib/api/schemas'
import { useText } from '#text'

/** Each says what comes next, so that nobody has to know the order. */
export function ProjectsWithoutEnvironment({ projects }: { projects: Project[] }) {
  const t = useText()
  if (!projects.length) return null
  return (
    <Section id="to-set-up" title={t('Not running anywhere yet')}>
      <ul className="divide-y rounded-xl border">
        {projects.map((project) => (
          <li key={project.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 px-4 py-3">
            <div className="min-w-0 flex-1 basis-60">
              <h3 className="truncate font-medium">
                <bdi>{project.name}</bdi>
              </h3>
              <p className="text-sm text-muted-foreground">
                {project.repository_count
                  ? t('Next: look at its design and make an environment.')
                  : t('Next: connect a repository.')}
              </p>
            </div>
            <Button asChild variant="outline">
              <Link href={`/projects/${project.id}`}>
                {t('Go on')}
                <span className="sr-only">: {project.name}</span>
              </Link>
            </Button>
          </li>
        ))}
      </ul>
    </Section>
  )
}
