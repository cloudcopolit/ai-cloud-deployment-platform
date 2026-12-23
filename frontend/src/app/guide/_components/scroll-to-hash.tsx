'use client'

import { useEffect } from 'react'

/** The text arrives after the page's frame, when the browser has already looked for the part named
 *  in the address. */
export function ScrollToHash() {
  useEffect(() => {
    const id = decodeURIComponent(window.location.hash.slice(1))
    if (id) document.getElementById(id)?.scrollIntoView()
  }, [])
  return null
}
