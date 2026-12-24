/** Where the parts of a drawing stand. Nothing here knows how it is drawn: the still picture and the
 *  one that can be moved take the same shape, so one can take the place of the other. */

/** Room around a drawing in pixels, and under it where the buttons are. */
export const EDGE = 26
export const FOOT = 64

export type Place = { x: number; y: number; width: number; height: number }

export type Part<Data> = Place & { id: string; /** what it is, for people who hear the drawing */ label: string; data: Data }

export type Frame = Place & {
  id: string
  title: string
  icon?: string
  subtitle?: string
  tone?: 'network' | 'plain'
  /** not certain yet, while a design is put together */
  faint?: boolean
}

/** A few words over a column: in its middle, or where it begins. */
export type Heading = Place & { id: string; text: string; align?: 'middle' | 'start' }

export type Link = {
  from: string
  to: string
  /** a request goes this way, or the first only has to be there for the second */
  kind: 'request' | 'needs'
  /** both ends work; without it the drawing is a design and says nothing about that */
  alive?: boolean
  /** not drawn yet, while a design is put together; `fresh` draws itself along its way */
  hidden?: boolean
  fresh?: boolean
}

export type Shape<Data> = {
  width: number
  height: number
  parts: Part<Data>[]
  frames: Frame[]
  headings?: Heading[]
  links: Link[]
  /** square corners for a few links; curves where many of them cross */
  lines: 'step' | 'curve'
  /** so many links that together they say nothing: they show when somebody looks at one part */
  faint?: boolean
}

export const linkId = (link: Pick<Link, 'from' | 'to'>) => `${link.from}>${link.to}`

/** The same drawing for somebody who reads from right to left. */
export function mirrored<Data>(shape: Shape<Data>): Shape<Data> {
  const turn = <P extends Place>(place: P): P => ({ ...place, x: shape.width - place.x - place.width })
  return { ...shape, parts: shape.parts.map(turn), frames: shape.frames.map(turn), headings: shape.headings?.map(turn) }
}

type Point = { x: number; y: number }

const CORNER = 12

/** Two straight pieces and a third between them, with round corners. */
function steps(a: Point, b: Point, across: boolean): string {
  // drawn along x; for the other direction the two axes change places
  const [a1, a2, b1, b2] = across ? [a.x, a.y, b.x, b.y] : [a.y, a.x, b.y, b.x]
  const at = (along: number, beside: number) => (across ? `${along} ${beside}` : `${beside} ${along}`)
  if (Math.abs(a2 - b2) < 1) return `M ${at(a1, a2)} L ${at(b1, b2)}`
  const [middle, way, side] = [(a1 + b1) / 2, Math.sign(b1 - a1) || 1, Math.sign(b2 - a2)]
  const round = Math.min(CORNER, Math.abs(b1 - a1) / 2, Math.abs(b2 - a2) / 2)
  return [
    `M ${at(a1, a2)}`,
    `L ${at(middle - way * round, a2)}`,
    `Q ${at(middle, a2)} ${at(middle, a2 + side * round)}`,
    `L ${at(middle, b2 - side * round)}`,
    `Q ${at(middle, b2)} ${at(middle + way * round, b2)}`,
    `L ${at(b1, b2)}`
  ].join(' ')
}

/** From the side of a part that faces the other, to the side of the other. Parts in one column that
 *  have others between them are joined around the outside. */
export function pathBetween(a: Place, b: Place, lines: 'step' | 'curve'): string {
  const [ay, by] = [a.y + a.height / 2, b.y + b.height / 2]
  const [ax, bx] = [a.x + a.width / 2, b.x + b.width / 2]
  const beside = b.x >= a.x + a.width || b.x + b.width <= a.x
  if (beside) {
    const way = bx > ax ? 1 : -1
    const [from, to] = [ax + (way * a.width) / 2, bx - (way * b.width) / 2]
    if (lines === 'step') return steps({ x: from, y: ay }, { x: to, y: by }, true)
    const middle = (from + to) / 2
    return `M ${from} ${ay} C ${middle} ${ay} ${middle} ${by} ${to} ${by}`
  }
  if (lines === 'curve' && Math.abs(by - ay) > a.height * 1.8) {
    const right = Math.max(a.x + a.width, b.x + b.width)
    return `M ${a.x + a.width} ${ay} C ${right + 36} ${ay} ${right + 36} ${by} ${b.x + b.width} ${by}`
  }
  const way = by > ay ? 1 : -1
  const [from, to] = [ay + (way * a.height) / 2, by - (way * b.height) / 2]
  if (lines === 'step') return steps({ x: ax, y: from }, { x: bx, y: to }, false)
  const middle = (from + to) / 2
  return `M ${ax} ${from} C ${ax} ${middle} ${bx} ${middle} ${bx} ${to}`
}
