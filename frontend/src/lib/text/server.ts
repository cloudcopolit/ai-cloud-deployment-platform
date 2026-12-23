import { headers } from 'next/headers'
import { cache, use } from 'react'

import { ARABIC } from './arabic'
import { asLanguage } from './language'
import { ENGLISH, makeSay, type Say } from './say'

const ARABIC_SAY = makeSay('ar', ARABIC)

/** For pages and other async components. src/proxy.ts reads the language out of the address. */
export const getText = cache(async (): Promise<Say> => {
  return asLanguage((await headers()).get('x-language')) === 'ar' ? ARABIC_SAY : ENGLISH
})

/** The same name works in every other component: `#text` is this file on the server and client.tsx
 *  in the browser (package.json, "imports"). */
export function useText(): Say {
  return use(getText())
}
