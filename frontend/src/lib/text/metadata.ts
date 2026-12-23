import type { Metadata } from 'next'

import { inLanguage } from './language'
import type { Say } from './say'

/** Tells search engines that both addresses are the same page, each for its readers. */
export function inBothLanguages(t: Say, path: string): Pick<Metadata, 'alternates'> {
  return {
    alternates: { canonical: t.to(path), languages: { en: path, ar: inLanguage('ar', path), 'x-default': path } }
  }
}
