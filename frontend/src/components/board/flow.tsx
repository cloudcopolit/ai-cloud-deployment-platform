'use client'

import {
  Background,
  Handle,
  Position,
  ReactFlow,
  useInternalNode,
  useNodesState,
  type Edge,
  type EdgeProps,
  type Node,
  type NodeProps,
  type ReactFlowInstance
} from '@xyflow/react'
import '@xyflow/react/dist/base.css'
import { Maximize, Minus, Plus } from 'lucide-react'
import { createContext, useContext, useEffect, useMemo, useRef, useState } from 'react'

import { Button } from '@/components/ui/button'
import { useStill } from '@/lib/use-still'
import { useText } from '#text'
import { Frame } from './frame'
import { Line } from './line'
import {
  EDGE,
  FOOT,
  linkId,
  pathBetween,
  type Frame as FrameShape,
  type Heading,
  type Link,
  type Part,
  type Place,
  type Shape
} from './shape'
import type { Look } from './still'

type Around = {
  look: Look<never>
  /** the part under the pointer or the focus, and those it has a link with */
  near: Set<string> | null
  chosen: string | null
  active: string | null
  lines: Shape<unknown>['lines']
  faint: boolean
  flows: boolean
}
const AroundParts = createContext<Around | null>(null)

type PartNode = Node<{ part: Part<never> }, 'part'>
type FrameNode = Node<{ frame: FrameShape }, 'frame'>
type HeadingNode = Node<{ heading: Heading }, 'heading'>
type AnyNode = PartNode | FrameNode | HeadingNode
type LinkEdge = Edge<{ link: Link }, 'link'>

/** Room around the drawing, and under it for the buttons, which never cover a part. `Board` has the same. */
const fitOf = (play: boolean) =>
  ({ padding: { x: `${EDGE}px`, top: `${EDGE}px`, bottom: `${play ? EDGE : FOOT}px` }, maxZoom: 1 }) as const
const NO_HANDLE = 'pointer-events-none size-px! min-h-0! min-w-0! border-0! opacity-0'

function PartOnBoard({ id, data }: NodeProps<PartNode>) {
  const around = useContext(AroundParts)
  if (!around) return null
  const LookOf = around.look
  return (
    <>
      <Handle type="target" position={Position.Left} isConnectable={false} className={NO_HANDLE} />
      <LookOf part={data.part} dimmed={around.near !== null && !around.near.has(id)} chosen={around.chosen === id} />
      <Handle type="source" position={Position.Right} isConnectable={false} className={NO_HANDLE} />
    </>
  )
}

/** Where a part stands now. Counted from the size it was given: a browser measures a board that leans
 *  in space as smaller than it is, and the ends of the lines would miss. */
function placeOf(node: ReturnType<typeof useInternalNode<PartNode>>): Place | null {
  if (!node) return null
  const { width, height } = node.data.part
  return { ...node.internals.positionAbsolute, width, height }
}

function LinkOnBoard({ source, target, data }: EdgeProps<LinkEdge>) {
  const around = useContext(AroundParts)
  const [from, to] = [placeOf(useInternalNode<PartNode>(source)), placeOf(useInternalNode<PartNode>(target))]
  const still = useStill()
  if (!from || !to || !data || !around) return null
  const d = pathBetween(from, to, around.lines)
  const touched = source === around.active || target === around.active
  return (
    <>
      <Line
        link={data.link}
        d={d}
        state={around.active === null ? (around.faint ? 'faint' : undefined) : touched ? 'lit' : 'dimmed'}
      />
      {around.flows && data.link.alive && !still
        ? [0, 1].map((k) => (
            <circle key={k} r="3.5" className="fill-foreground">
              <animateMotion dur="2.2s" begin={`${k * -1.1}s`} repeatCount="indefinite" path={d} />
            </circle>
          ))
        : null}
    </>
  )
}

const nodeTypes = {
  part: PartOnBoard,
  frame: ({ data }: NodeProps<FrameNode>) => <Frame frame={data.frame} />,
  heading: ({ data }: NodeProps<HeadingNode>) => (
    <p
      className="text-xs whitespace-nowrap text-muted-foreground"
      style={{ width: data.heading.width, textAlign: data.heading.align === 'start' ? 'start' : 'center' }}
    >
      {data.heading.text}
    </p>
  )
}
const edgeTypes = { link: LinkOnBoard }

/** What only stands there: no way to choose or move it. */
const STILL = { draggable: false, selectable: false, focusable: false, zIndex: -1 } as const

function nodesOf(shape: Shape<never>): AnyNode[] {
  return [
    ...(shape.headings ?? []).map(
      (heading): HeadingNode => ({
        id: `heading:${heading.id}`,
        type: 'heading',
        position: { x: heading.x, y: heading.y },
        width: heading.width,
        height: heading.height,
        data: { heading },
        ...STILL
      })
    ),
    ...shape.frames.map(
      (frame): FrameNode => ({
        id: `frame:${frame.id}`,
        type: 'frame',
        position: { x: frame.x, y: frame.y },
        width: frame.width,
        height: frame.height,
        data: { frame },
        ...STILL
      })
    ),
    ...shape.parts.map(
      (part): PartNode => ({
        id: part.id,
        type: 'part',
        position: { x: part.x, y: part.y },
        width: part.width,
        height: part.height,
        ariaLabel: part.label,
        data: { part }
      })
    )
  ]
}

function Buttons({ flow, fit }: { flow: ReactFlowInstance<AnyNode, LinkEdge> | null; fit: ReturnType<typeof fitOf> }) {
  const t = useText()
  const still = useStill()
  const duration = still ? 0 : 150
  return (
    <div className="absolute start-3 bottom-3 z-10 flex gap-0.5 rounded-lg border bg-popover p-1">
      <Button variant="ghost" size="icon-sm" aria-label={t('Smaller')} onClick={() => flow?.zoomOut({ duration })}>
        <Minus aria-hidden />
      </Button>
      <Button variant="ghost" size="icon-sm" aria-label={t('Larger')} onClick={() => flow?.zoomIn({ duration })}>
        <Plus aria-hidden />
      </Button>
      <Button variant="ghost" size="icon-sm" aria-label={t('Show all')} onClick={() => flow?.fitView({ ...fit, duration })}>
        <Maximize aria-hidden />
      </Button>
    </div>
  )
}

export type FlowProps<Data> = {
  shape: Shape<Data>
  look: Look<Data>
  label: string
  /** a part was opened, or closed again */
  onOpen?: (id: string | null) => void
  open?: string | null
  /** the parts can be moved, and dots run along the links that work: for the public page */
  play?: boolean
  onReady?: () => void
}

/** The drawing on React Flow (ADR-105). Loaded by `Board` when it comes near the screen. */
export function Flow<Data>({ shape: given, look, label, open = null, onOpen, play = false, onReady }: FlowProps<Data>) {
  const t = useText()
  // React Flow knows nothing of what a part is; only `look` does
  const shape = given as unknown as Shape<never>
  const [nodes, setNodes, onNodesChange] = useNodesState<AnyNode>(nodesOf(shape))
  const [flow, setFlow] = useState<ReactFlowInstance<AnyNode, LinkEdge> | null>(null)
  const [active, setActive] = useState<string | null>(null)
  const box = useRef<HTMLDivElement>(null)
  const moved = useRef(false)
  const room = useMemo(() => fitOf(play), [play])
  const size = `${shape.width}x${shape.height}`

  // news about a part changes the part; it stays where somebody put it, unless all places are new
  const drawn = useRef(size)
  useEffect(() => {
    const same = drawn.current === size
    drawn.current = size
    setNodes((before) => {
      const old = new Map(before.map((node) => [node.id, node]))
      return nodesOf(shape).map((node) => {
        const was = old.get(node.id)
        return {
          ...node,
          position: same && was ? was.position : node.position,
          measured: was?.measured,
          selected: node.id === open
        }
      })
    })
  }, [shape, size, open, setNodes])

  useEffect(() => {
    if (!flow || !box.current) return
    moved.current = false
    const fit = () => {
      if (!moved.current) void flow.fitView(room)
    }
    const observer = new ResizeObserver(fit)
    observer.observe(box.current)
    return () => observer.disconnect()
  }, [flow, size, room])

  const edges = useMemo(() => {
    const names = new Map(shape.parts.map(({ id, label: name }) => [id, name]))
    return shape.links.map(
      (link): LinkEdge => ({
        id: linkId(link),
        source: link.from,
        target: link.to,
        type: 'link',
        data: { link },
        focusable: false,
        ariaLabel: `${names.get(link.from)} → ${names.get(link.to)}`
      })
    )
  }, [shape.links, shape.parts])
  const looked = active ?? open
  const around = useMemo(
    (): Around => ({
      look: look as unknown as Look<never>,
      near: looked
        ? new Set([looked, ...shape.links.filter((l) => l.from === looked || l.to === looked).flatMap((l) => [l.from, l.to])])
        : null,
      active: looked,
      chosen: open,
      lines: shape.lines,
      faint: shape.faint ?? false,
      flows: play
    }),
    [look, looked, open, play, shape.faint, shape.lines, shape.links]
  )
  const opens = onOpen !== undefined

  return (
    <AroundParts value={around}>
      {/* the drawing has one direction of its own; `mirrored` turned it already */}
      <div ref={box} dir="ltr" className="absolute inset-0">
        <ReactFlow
          nodes={nodes}
          edges={edges}
          nodeTypes={nodeTypes}
          edgeTypes={edgeTypes}
          onNodesChange={onNodesChange}
          onInit={(instance) => {
            setFlow(instance)
            void instance.fitView(room)
            onReady?.()
          }}
          onMoveStart={(event) => {
            if (event) moved.current = true
          }}
          onNodeClick={opens ? (_, node) => onOpen(node.type === 'part' && node.id !== open ? node.id : null) : undefined}
          onPaneClick={opens ? () => onOpen(null) : undefined}
          onKeyDown={(event) => {
            const id = (event.target as HTMLElement).dataset.id
            if (!opens || !id) return
            if (event.key === 'Enter' || event.key === ' ') {
              event.preventDefault()
              onOpen(id === open ? null : id)
            } else if (event.key === 'Escape') onOpen(null)
          }}
          onNodeMouseEnter={play ? undefined : (_, node) => setActive(node.type === 'part' ? node.id : null)}
          onNodeMouseLeave={play ? undefined : () => setActive(null)}
          onFocus={(event) => setActive(play ? null : ((event.target as HTMLElement).dataset.id ?? null))}
          onBlur={() => setActive(null)}
          attributionPosition={t.language === 'ar' ? 'bottom-left' : 'bottom-right'}
          fitView
          fitViewOptions={room}
          minZoom={0.15}
          maxZoom={2}
          nodesConnectable={false}
          nodesDraggable={play}
          elementsSelectable={play}
          edgesFocusable={false}
          panOnDrag={play ? false : [0]}
          zoomOnScroll={false}
          zoomOnDoubleClick={false}
          zoomOnPinch={!play}
          preventScrolling={false}
          deleteKeyCode={null}
          selectionKeyCode={null}
          multiSelectionKeyCode={null}
          aria-label={label}
          ariaLabelConfig={{
            'node.a11yDescription.default': play
              ? t('Press Enter to choose it, then move it with the arrow keys.')
              : opens
                ? t('Press Enter for details.')
                : '',
            'node.a11yDescription.keyboardDisabled': opens ? t('Press Enter for details.') : '',
            'edge.a11yDescription.default': ''
          }}
        >
          <Background gap={24} size={1.5} color="var(--border-strong)" className="opacity-50" />
        </ReactFlow>
      </div>
      {play ? null : <Buttons flow={flow} fit={room} />}
    </AroundParts>
  )
}
