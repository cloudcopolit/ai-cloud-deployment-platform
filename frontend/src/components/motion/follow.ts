import {
  animate,
  frame,
  cancelFrame,
  hover,
  inView,
  motionValue,
  press,
  scroll,
  springValue,
  styleEffect,
  transformValue
} from 'motion'

/*
 * One function for each mark of `parts.tsx`. Each takes an element that is complete already, moves it,
 * and returns what stops it. Only `transform` and `opacity` change.
 */

type Stop = () => void

const all =
  (...stops: Stop[]): Stop =>
  () =>
    stops.forEach((stop) => stop())

function on<K extends keyof HTMLElementEventMap>(
  element: HTMLElement,
  type: K,
  does: (event: HTMLElementEventMap[K]) => void
): Stop {
  element.addEventListener(type, does)
  return () => element.removeEventListener(type, does)
}

/** Where the pointer is in an element, from 0 to 1. A finger does not lean anything. */
function pointer(element: HTMLElement, moved: (x: number, y: number) => void, left: () => void): Stop {
  return all(
    on(element, 'pointermove', (event) => {
      if (event.pointerType !== 'mouse') return
      const box = element.getBoundingClientRect()
      moved((event.clientX - box.left) / box.width, (event.clientY - box.top) / box.height)
    }),
    on(element, 'pointerleave', left)
  )
}

const below = (element: Element) => element.getBoundingClientRect().top > innerHeight
const IN_VIEW = { margin: '0px 0px -8% 0px' } as const

/** What is still under the edge of the screen is set back and comes when it is reached. What can be
 *  seen already stays where it is. */
function comes(
  element: HTMLElement,
  parts: HTMLElement[],
  from: { y: number | string; rotateX?: number },
  each: number,
  delay = 0
): Stop {
  if (!below(element)) return () => undefined
  const back = parts.map((part) => animate(part, from, { duration: 0 }))
  const sight = inView(
    element,
    () => {
      parts.forEach((part, i) =>
        animate(
          part,
          { y: 0, ...(from.rotateX ? { rotateX: 0 } : null) },
          { type: 'spring', stiffness: 120, damping: 18, delay: delay + i * each }
        )
      )
    },
    IN_VIEW
  )
  return all(sight, () => back.forEach((one) => one.cancel()))
}

const rise = (element: HTMLElement) => comes(element, [element], { y: 36 }, 0, Number(element.dataset.after) * 0.06)
const title = (element: HTMLElement) =>
  comes(element, [...element.querySelectorAll<HTMLElement>('[data-word]')], { y: '45%', rotateX: -50 }, 0.045)

function tilt(element: HTMLElement): Stop {
  const spring = { stiffness: 220, damping: 18 }
  const [x, y] = [springValue<number>(0, spring), springValue<number>(0, spring)]
  return all(
    styleEffect(element, { rotateY: x, rotateX: y, transformPerspective: motionValue(900) }),
    pointer(
      element,
      (left, top) => {
        x.set((left - 0.5) * 16)
        y.set((0.5 - top) * 16)
        element.style.setProperty('--light-x', `${left * 100}%`)
        element.style.setProperty('--light-y', `${top * 100}%`)
      },
      () => {
        x.set(0)
        y.set(0)
      }
    )
  )
}

function magnet(element: HTMLElement): Stop {
  const spring = { stiffness: 260, damping: 16 }
  const [x, y, scale] = [springValue<number>(0, spring), springValue<number>(0, spring), springValue<number>(1, spring)]
  return all(
    styleEffect(element, { x, y, scale }),
    pointer(
      element,
      (left, top) => {
        x.set((left - 0.5) * element.offsetWidth * 0.25)
        y.set((top - 0.5) * element.offsetHeight * 0.35)
      },
      () => {
        x.set(0)
        y.set(0)
      }
    ),
    press(element, () => {
      scale.set(0.96)
      return () => scale.set(1)
    })
  )
}

/** Leans a little towards the pointer, wherever it is on the screen. */
function radar(element: HTMLElement): Stop {
  const spring = { stiffness: 60, damping: 20 }
  const [x, y] = [springValue<number>(0, spring), springValue<number>(0, spring)]
  const area = element.parentElement ?? element
  return all(
    styleEffect(element, { x, y }),
    on(area, 'pointermove', (event) => {
      if (event.pointerType !== 'mouse') return
      x.set((event.clientX / innerWidth - 0.5) * 36)
      y.set((event.clientY / innerHeight - 0.5) * 36)
    })
  )
}

/** Lies down until it is read. */
function lean(element: HTMLElement): Stop {
  const rotateX = springValue<number>(0, { stiffness: 120, damping: 24 })
  return all(
    styleEffect(element, { rotateX, transformPerspective: motionValue(1400) }),
    scroll((read: number) => rotateX.set((1 - read) * 16), { target: element, offset: ['start end', 'start 25%'] })
  )
}

/** The line under the header, from the side where the text begins. */
function read(element: HTMLElement): Stop {
  const soFar = springValue<number>(0, { stiffness: 140, damping: 28 })
  const side = getComputedStyle(element).direction === 'rtl' ? -1 : 1
  return all(
    styleEffect(element, { x: transformValue(() => `${side * (soFar.get() - 1) * 100}%`) }),
    scroll((progress: number) => soFar.set(progress))
  )
}

/** The way beside the stops: a line that grows, and the arrow at its end. */
function way(element: HTMLElement): Stop {
  const target = element.parentElement ?? element
  const [line, arrow] = element.children as unknown as HTMLElement[]
  const gone = springValue<number>(0, { stiffness: 140, damping: 26 })
  return all(
    styleEffect(line, { scaleY: gone }),
    styleEffect(arrow, { y: transformValue(() => `${gone.get() * 100}%`) }),
    scroll((progress: number) => gone.set(progress), { target, offset: ['start 55%', 'end 60%'] })
  )
}

/**
 * A row without an end: the list stands in it twice, and it moves by half of its width. A little faster
 * while somebody scrolls; it stands still under the pointer, under the focus and out of sight.
 */
function row(element: HTMLElement): Stop {
  const speed = Number(element.dataset.speed)
  const track = element.firstElementChild as HTMLElement
  const [at, push] = [motionValue(0), springValue<number>(0, { stiffness: 300, damping: 50 })]
  let [held, seen, before] = [false, false, scrollY]
  const step = ({ delta }: { delta: number }) => {
    const passed = Math.min(delta, 50) / 1000
    push.set(passed ? Math.min(5, Math.abs(scrollY - before) / passed / 400) : 0)
    before = scrollY
    if (held || !seen) return
    at.set((((at.get() + (speed + Math.sign(speed) * push.get() * 1.4) * passed) % 50) + 50) % 50)
  }
  frame.update(step, true)
  const hold = (value: boolean) => () => {
    held = value
  }
  return all(
    () => cancelFrame(step),
    styleEffect(track, { x: transformValue(() => `-${at.get()}%`) }),
    inView(element, () => {
      seen = true
      return () => {
        seen = false
      }
    }),
    on(element, 'pointerenter', hold(true)),
    on(element, 'pointerleave', hold(false)),
    on(element, 'focusin', hold(true)),
    on(element, 'focusout', hold(false)),
    hover(element.querySelectorAll('li'), (tile) => {
      const spring = { type: 'spring', stiffness: 300, damping: 16 } as const
      animate(tile, { y: -6, scale: 1.06, rotateX: 14, rotateY: -14, transformPerspective: 520 }, spring)
      return () => void animate(tile, { y: 0, scale: 1, rotateX: 0, rotateY: 0 }, spring)
    })
  )
}

const MARKS: Record<string, (element: HTMLElement) => Stop> = { rise, title, tilt, magnet, radar, lean, read, way, row }

export function follow(page: Document): Stop {
  return all(
    ...[...page.querySelectorAll<HTMLElement>('[data-motion]')].map((element) => MARKS[element.dataset.motion ?? ''](element))
  )
}
