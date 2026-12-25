'use client'

import { useEffect, useState, type RefObject } from 'react'

/** Whether an element came near the screen, once. `margin` as in CSS: how near is near. */
export function useSeen(element: RefObject<Element | null>, margin: string): boolean {
  const [seen, setSeen] = useState(false)
  useEffect(() => {
    if (!element.current || seen) return
    const sight = new IntersectionObserver(([entry]) => entry.isIntersecting && setSeen(true), { rootMargin: margin })
    sight.observe(element.current)
    return () => sight.disconnect()
  }, [element, margin, seen])
  return seen
}
