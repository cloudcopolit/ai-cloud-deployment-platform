import { Section as Part } from '@/components/app/section'

/** The heading makes the id, so that a link can lead to it. */
export function Section({ title, children, action }: { title: string; children: React.ReactNode; action?: React.ReactNode }) {
  return (
    <Part id={title.toLowerCase().replaceAll(/[^a-z0-9]+/g, '-')} title={title} aside={action} className="min-w-0">
      {children}
    </Part>
  )
}
