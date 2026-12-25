import { Still } from '@/components/board/still'
import { ArchitecturePlanSchema } from '@/lib/api/schemas'
import { PartLook } from './part-look'
import { shapesOf } from './shape'

/** Half its size, and never most of a screen. */
const roomFor = ({ height }: { height: number }) => `min(${Math.round(height * 0.55)}px, 26rem)`

/** The design as a small picture beside its name: the same drawing as on its page, which is one click
 *  away. A design in a form this page does not know has none. */
export function SmallMap({ data }: { data: unknown }) {
  const plan = ArchitecturePlanSchema.safeParse(data)
  if (!plan.success || !plan.data.components.length) return null
  const { wide, tall } = shapesOf(plan.data)
  const label = `Drawing of the design: ${wide.parts.map((part) => part.label).join(', ')}`
  return (
    <div className="@container w-full py-2">
      <div className="hidden @2xl:grid" style={{ height: roomFor(wide) }}>
        <Still shape={wide} look={PartLook} label={label} />
      </div>
      <div className="grid @2xl:hidden" style={{ height: roomFor(tall) }}>
        <Still shape={tall} look={PartLook} label={label} />
      </div>
    </div>
  )
}
