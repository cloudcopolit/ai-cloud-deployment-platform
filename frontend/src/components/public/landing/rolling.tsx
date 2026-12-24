'use client'

import type { NumberFlowProps } from '@number-flow/react'
import { useEffect, useState, type ComponentType } from 'react'

type Digits = ComponentType<NumberFlowProps>

/** A number that rolls to its next value. The first value is plain text; what rolls it comes later,
 *  so that a page does not wait for it. */
export function Rolling({ value, format, prefix = '', ...rest }: NumberFlowProps & { value: number }) {
  const [Flow, setFlow] = useState<Digits | null>(null)
  useEffect(() => {
    let here = true
    void import('@number-flow/react').then((file) => here && setFlow(() => file.default as Digits))
    return () => {
      here = false
    }
  }, [])
  if (Flow) return <Flow value={value} format={format} prefix={prefix} locales="en-US" {...rest} />
  return <span>{prefix + new Intl.NumberFormat('en-US', format).format(value)}</span>
}
