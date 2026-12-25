'use client'

import { Direction } from 'radix-ui'

import { OUTSIDE } from './arabic/outside'
import { Texts } from './client'
import { makeSay } from './say'

const SAY = makeSay('ar', OUTSIDE)

/** The dictionary for the browser. Loaded through arabic-texts.tsx. */
export function ArabicProvider({ children }: { children: React.ReactNode }) {
  return (
    <Texts value={SAY}>
      <Direction.Provider dir="rtl">{children}</Direction.Provider>
    </Texts>
  )
}
