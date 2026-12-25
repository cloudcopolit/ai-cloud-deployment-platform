import type { Plain } from '@/lib/text/say'

/** Parts of the landing page that the header and "Go to" lead to. */
export const PLACES_ON_PAGE = [
  { id: 'how-it-works', name: 'How it works' },
  { id: 'times', name: 'Measured times' },
  { id: 'places', name: 'AWS or your server' },
  { id: 'control', name: 'Control' }
] as const satisfies { id: string; name: Plain }[]
