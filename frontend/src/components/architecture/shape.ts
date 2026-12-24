import type { Frame, Heading, Link, Part, Shape } from '@/components/board/shape'
import type { ArchitecturePlan, PlanComponent } from '@/lib/api/schemas'
import { AWS_ICONS } from '@/lib/aws-icons/manifest'
import { ENGLISH, type Plain, type Say } from '@/lib/text/say'
import { linkKey, type Reveal } from './build'
import { describe, edgesOf, hasManyContainers, type Edge } from './catalog'
import { columnsOf, linksOf, type Column } from './service-map-layout'

/** What a part of the drawing shows. */
export type PartData = {
  /** `null` for the visitors: they are no part of the design */
  component: PlanComponent | null
  icon: string | null
  name: string
  under: string
  /** not placed yet, or placed a moment ago, while a design is put together */
  hidden?: boolean
  fresh?: boolean
}

const VISITORS = 'users'
const [WIDTH, HEIGHT, BETWEEN] = [192, 52, 12]
/** Room in a frame: beside its parts, and over them for its name. */
const [SIDE, HEAD, HEADING] = [20, 44, 24]
/** Between two columns, for the links. */
const WAY = 48

/** Second line of a container among many: the port the others use, or what it is there for. */
function underName(component: PlanComponent, label: string, t: Say): string {
  const { role, container_port: port, databases } = component.config
  if (role === 'service') return port ? t('port {port}', { port: String(port) }) : label
  if (Array.isArray(databases) && databases.length > 1)
    return t.list([label, t('{count} databases', { count: databases.length })])
  return label
}

type Item = { id: string; label: string; data: PartData }

function itemOf(component: PlanComponent, many: boolean, reveal: Reveal | null, t: Say): Item {
  const { label: said, iconSrc, zone } = describe(component)
  const label = t.known(said)
  // a container is known by its name, a service of AWS by what it is
  const named = zone === 'compute' || (many && zone === 'data')
  const [name, under] = named ? [component.id, underName(component, label, t)] : [label, component.id]
  return {
    id: component.id,
    label: t.list([name, under]),
    data: {
      component,
      icon: iconSrc,
      name,
      under,
      hidden: reveal !== null && !reveal.nodes.has(component.id),
      fresh: reveal?.fresh === component.id
    }
  }
}

type Layout = Pick<Shape<PartData>, 'width' | 'height' | 'parts' | 'frames' | 'headings'>
type Groups = { visitors: Item; edge: Item[]; columns: { title: string; items: Item[] }[]; around: Item[]; network: boolean }

const stack = (count: number) => count * HEIGHT + Math.max(0, count - 1) * BETWEEN
const at = (item: Item, x: number, y: number): Part<PartData> => ({ ...item, x, y, width: WIDTH, height: HEIGHT })

/** From the visitors on the left to the data on the right. */
function wide(
  { visitors, edge, columns, around, network }: Groups,
  frames: Record<'cloud' | 'network', Omit<Frame, 'x' | 'y' | 'width' | 'height'>>
): Layout {
  const cloud = WIDTH + WAY
  const inside = cloud + SIDE + (edge.length ? WIDTH + WAY : 0)
  const inner = Math.max(stack(1), stack(edge.length), ...columns.map((column) => stack(column.items.length)))
  const pad = network ? SIDE : 0
  const box = {
    x: inside,
    y: HEAD,
    width: columns.length * (WIDTH + WAY) - WAY + 2 * pad,
    height: (network ? HEAD : 0) + HEADING + inner + pad
  }
  const middle = box.y + (network ? HEAD : 0) + HEADING + inner / 2
  const column = (items: Item[], x: number) =>
    items.map((item, i) => at(item, x, middle - stack(items.length) / 2 + i * (HEIGHT + BETWEEN)))
  const headings: Heading[] = []
  const parts = [at(visitors, 0, middle - HEIGHT / 2), ...column(edge, cloud + SIDE)]
  columns.forEach(({ title, items }, i) => {
    const x = box.x + pad + i * (WIDTH + WAY)
    headings.push({ id: title, text: title, x, y: box.y + (network ? HEAD : 0) - 4, width: WIDTH, height: 16 })
    parts.push(...column(items, x))
  })
  const right = box.x + box.width + SIDE
  let bottom = box.y + box.height
  if (around.length) {
    const each = WIDTH + BETWEEN
    const inRow = Math.max(1, Math.floor((right - SIDE - (cloud + SIDE) + BETWEEN) / each))
    around.forEach((item, i) => {
      const [row, place] = [Math.floor(i / inRow), i % inRow]
      const inThis = Math.min(inRow, around.length - row * inRow)
      const start = (cloud + right) / 2 - (inThis * each - BETWEEN) / 2
      parts.push(at(item, start + place * each, bottom + 2 * BETWEEN + row * (HEIGHT + BETWEEN)))
    })
    bottom += 2 * BETWEEN + stack(Math.ceil(around.length / inRow))
  }
  return {
    width: right,
    height: bottom + SIDE,
    parts,
    headings,
    frames: [
      { ...frames.cloud, x: cloud, y: 0, width: right - cloud, height: bottom + SIDE },
      ...(network ? [{ ...frames.network, ...box }] : [])
    ]
  }
}

/** The same from top to bottom, two parts in a row, for a phone. */
function tall({ visitors, edge, columns, around, network }: Groups, frames: Parameters<typeof wide>[1]): Layout {
  const pad = network ? SIDE : 0
  const width = 2 * WIDTH + BETWEEN + 2 * (SIDE + pad)
  const parts = [at(visitors, (width - WIDTH) / 2, 0)]
  const headings: Heading[] = []
  let y = HEIGHT + WAY / 2 + HEAD
  const band = (items: Item[]) => {
    items.forEach((item, i) => {
      const alone = i === items.length - 1 && i % 2 === 0
      parts.push(
        at(
          item,
          alone ? (width - WIDTH) / 2 : SIDE + pad + (i % 2) * (WIDTH + BETWEEN),
          y + Math.floor(i / 2) * (HEIGHT + BETWEEN)
        )
      )
    })
    y += stack(Math.ceil(items.length / 2))
  }
  if (edge.length) {
    band(edge)
    y += WAY / 2
  }
  const top = y
  if (network) y += HEAD - BETWEEN
  columns.forEach(({ title, items }) => {
    headings.push({ id: title, text: title, x: SIDE + pad, y, width: WIDTH / 2, height: 16, align: 'start' })
    y += HEADING
    band(items)
    y += WAY / 2
  })
  if (columns.length) y -= WAY / 2 - pad
  const end = y
  if (around.length) {
    y += 2 * BETWEEN
    band(around)
  }
  y += SIDE
  return {
    width,
    height: y,
    parts,
    headings,
    frames: [
      { ...frames.cloud, x: 0, y: HEIGHT + WAY / 2, width, height: y - HEIGHT - WAY / 2 },
      ...(network ? [{ ...frames.network, x: SIDE, y: top, width: width - 2 * SIDE, height: end - top }] : [])
    ]
  }
}

/** A few containers in the order a request goes; many in the order they call each other. */
function groupsOf(plan: ArchitecturePlan, many: boolean, reveal: Reveal | null, t: Say): Groups {
  const inZone = (zone: string) => plan.components.filter((c) => describe(c).zone === zone)
  const column = (title: Plain, items: PlanComponent[]): Column => ({ title, items })
  const columns = [
    column('Load balancing', inZone('ingress')),
    ...(many ? columnsOf(plan.components) : [column('Compute', inZone('compute')), column('Data', inZone('data'))])
  ]
  const items = (of: PlanComponent[]) => of.map((component) => itemOf(component, many, reveal, t))
  return {
    visitors: {
      id: VISITORS,
      label: t('Visitors'),
      data: { component: null, icon: AWS_ICONS.users.src, name: t('Visitors'), under: t('from the internet') }
    },
    edge: items(inZone('edge')),
    columns: columns
      .filter((c) => c.items.length)
      .map((c) => ({ title: many ? `${t(c.title)} ${c.items.length}` : t(c.title), items: items(c.items) })),
    around: items(inZone('regional')),
    network: plan.components.some((c) => c.type === 'vpc')
  }
}

const requests = (edges: Edge[]) => edges.filter((edge) => edge.kind === 'request')

function linksIn(plan: ArchitecturePlan, many: boolean, reveal: Reveal | null): Link[] {
  // among many, whom a container calls says more than what has to be there before it
  const edges = many ? [...requests(edgesOf(plan.components)), ...linksOf(plan.components)] : edgesOf(plan.components)
  const seen = new Set<string>()
  return edges.flatMap((edge) => {
    const key = linkKey(edge)
    if (seen.has(key)) return []
    seen.add(key)
    return [
      {
        from: edge.from,
        to: edge.to,
        kind: edge.kind === 'request' ? ('request' as const) : ('needs' as const),
        hidden: reveal !== null && !reveal.links.has(key),
        fresh: reveal?.links.has(key)
      }
    ]
  })
}

/** The drawing of a design, for a wide place and for a narrow one. `reveal`: what is on it so far. */
export function shapesOf(
  plan: ArchitecturePlan,
  t: Say = ENGLISH,
  reveal: Reveal | null = null
): { wide: Shape<PartData>; tall: Shape<PartData> } {
  const many = hasManyContainers(plan.components)
  const groups = groupsOf(plan, many, reveal, t)
  const frames = {
    cloud: { id: 'cloud', title: 'AWS', subtitle: plan.region, icon: AWS_ICONS.group_aws_cloud.src },
    network: {
      id: 'network',
      title: t('Private network'),
      icon: AWS_ICONS.group_vpc.src,
      tone: 'network' as const,
      faint: reveal !== null && !reveal.frame
    }
  }
  const rest = { links: linksIn(plan, many, reveal), lines: many ? ('curve' as const) : ('step' as const), faint: many }
  return { wide: { ...wide(groups, frames), ...rest }, tall: { ...tall(groups, frames), ...rest } }
}
