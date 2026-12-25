import type { Dictionary } from '../say'
import { FROM_THE_API } from './from-the-api'
import { PEOPLE } from './people'
import { PRICES } from './prices'
import { PUBLIC } from './public'
import { SHARED } from './shared'

/** What the pages before the sign-in say. The browser loads this one there, and all of it inside. */
export const OUTSIDE = { ...SHARED, ...PUBLIC, ...PRICES, ...PEOPLE, ...FROM_THE_API } as const satisfies Dictionary
