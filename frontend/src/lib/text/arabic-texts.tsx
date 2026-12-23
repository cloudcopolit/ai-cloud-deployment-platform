'use client'

import dynamic from 'next/dynamic'

/** A chunk of its own: only Arabic pages load the dictionary (10 KB). */
export const ArabicTexts = dynamic(() => import('./arabic-provider').then((file) => file.ArabicProvider))
