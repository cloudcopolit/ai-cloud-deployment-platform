'use client'

import { ARABIC } from './arabic'
import { Texts } from './client'
import { makeSay } from './say'

const SAY = makeSay('ar', ARABIC)

/** The words of the signed-in pages, inside of what every Arabic page has. */
export function ArabicProduct({ children }: { children: React.ReactNode }) {
  return <Texts value={SAY}>{children}</Texts>
}
