import { useEffect, useRef } from 'react'

/** Calls `does` when `value` becomes true while somebody looks, and not when it was true already. */
export function useTurned(value: boolean, does: () => void) {
  const before = useRef(value)
  const act = useRef(does)
  useEffect(() => {
    act.current = does
  })
  useEffect(() => {
    if (value && !before.current) act.current()
    before.current = value
  }, [value])
}
