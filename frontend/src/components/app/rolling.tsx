'use client'

import type { NumberFlowProps } from '@number-flow/react'
import { useEffect, useState, type ComponentType } from 'react'

import { useStill } from '@/lib/use-still'

type Digits = ComponentType<NumberFlowProps>

/** A little longer than the digits need. */
const ROLL_MS = 1_000

/**
 * A number that rolls to its next value. At rest it is plain text, which can be found, selected and
 * copied: what rolls has all ten digits in every place. It comes after the page, and only for people
 * who did not ask for less motion.
 */
export function Rolling({ value, format, prefix = '', ...rest }: NumberFlowProps & { value: number }) {
  const still = useStill()
  const [Flow, setFlow] = useState<Digits | null>(null)
  const [settled, setSettled] = useState(value)
  const [next, setNext] = useState(value)
  useEffect(() => {
    if (still) return
    let here = true
    void import('@number-flow/react').then((file) => here && setFlow(() => file.default as Digits))
    return () => {
      here = false
    }
  }, [still])
  useEffect(() => {
    // the digits have to stand on the old value once before they can roll to the new one
    const frame = requestAnimationFrame(() => setNext(value))
    const end = setTimeout(() => setSettled(value), ROLL_MS)
    return () => {
      cancelAnimationFrame(frame)
      clearTimeout(end)
    }
  }, [value])
  if (Flow && !still && settled !== value) return <Flow value={next} format={format} prefix={prefix} locales="en-US" {...rest} />
  return <span>{prefix + new Intl.NumberFormat('en-US', format).format(value)}</span>
}
