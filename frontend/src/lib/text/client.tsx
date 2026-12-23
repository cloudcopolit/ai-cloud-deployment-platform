'use client'

import { createContext, useContext } from 'react'

import { ENGLISH, type Say } from './say'

/** English without a provider. */
export const Texts = createContext<Say>(ENGLISH)

export function useText(): Say {
  return useContext(Texts)
}
