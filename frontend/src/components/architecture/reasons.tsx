import { Notice } from '@/components/app/states'
import { Badge } from '@/components/ui/badge'
import type { DesignReasons, Requirement } from '@/lib/api/schemas'
import { Comparison } from './comparison'

const ORIGIN: Record<Requirement['source'], string> = {
  code: 'Your code',
  answer: 'You answered',
  workload: 'You said',
  rule: 'Our rule',
  default: 'Assumed'
}

/** What the design has to do, where that comes from, and which part does it. */
export function DesignReasonsSection({ reasons }: { reasons: DesignReasons }) {
  const open = reasons.requirements.filter((requirement) => requirement.met_by.length === 0)
  const met = reasons.requirements.filter((requirement) => requirement.met_by.length > 0)
  return (
    <>
      <section aria-labelledby="requirements" className="min-w-0 space-y-3">
        <div>
          <h2 id="requirements" className="font-display text-lg font-semibold">
            What it has to do
          </h2>
          <p className="text-sm text-muted-foreground">
            Every requirement says where it comes from, and every part of the design answers at least one.
          </p>
        </div>
        {open.length ? (
          <Notice tone="warning" title="Nothing in this design answers">
            <ul className="space-y-1">
              {open.map((requirement) => (
                <li key={requirement.id}>
                  <span className="text-foreground">{requirement.statement}</span> {requirement.note}
                </li>
              ))}
            </ul>
          </Notice>
        ) : null}
        {reasons.unasked.length ? (
          <Notice tone="warning" title={`Nothing asks for ${reasons.unasked.join(', ')}`}>
            Somebody added it by hand. It costs money and answers no requirement we know of.
          </Notice>
        ) : null}
        <div tabIndex={0} role="region" aria-label="Requirements" className="overflow-x-auto rounded-2xl border">
          <table className="w-full text-left text-sm">
            <thead className="bg-muted/50 text-xs text-muted-foreground">
              <tr>
                {['Requirement', 'Where it comes from', 'Answered by'].map((title) => (
                  <th key={title} scope="col" className="px-3 py-2 font-medium whitespace-nowrap">
                    {title}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y">
              {met.map((requirement) => (
                <tr key={requirement.id} className="align-top">
                  <td className="min-w-56 px-3 py-2">{requirement.statement}</td>
                  <td className="px-3 py-2">
                    <Badge variant="secondary">{ORIGIN[requirement.source]}</Badge>
                    {requirement.where.map((place) => (
                      <code key={place} className="mt-1 block text-xs break-all text-muted-foreground">
                        {place}
                      </code>
                    ))}
                  </td>
                  <td className="px-3 py-2 font-mono text-xs">{requirement.met_by.join(', ')}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {reasons.options.length ? (
        <section aria-labelledby="ways" className="space-y-3">
          <div>
            <h2 id="ways" className="font-display text-lg font-semibold">
              Ways to run it
            </h2>
            <p className="text-sm text-muted-foreground">
              What CloudPilot can deploy today, scored by fixed rules. You choose the place and the size for each
              environment, so testing can be small and production safe. Prices as of {reasons.pricing_as_of}.
            </p>
          </div>
          <Comparison reasons={reasons} />
          <details className="rounded-2xl border p-4 text-sm">
            <summary className="cursor-pointer font-medium">What we left out, and why</summary>
            <dl className="mt-3 space-y-2">
              {reasons.left_out.map((other) => (
                <div key={other.name} className="grid gap-x-3 sm:grid-cols-[14rem_1fr]">
                  <dt className="font-medium">{other.name}</dt>
                  <dd className="text-muted-foreground">{other.reason}</dd>
                </div>
              ))}
            </dl>
          </details>
        </section>
      ) : null}
    </>
  )
}
