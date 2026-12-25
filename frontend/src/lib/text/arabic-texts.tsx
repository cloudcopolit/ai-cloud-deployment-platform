'use client'

import dynamic from 'next/dynamic'

/** Chunks of their own: only Arabic pages load a dictionary (10 KB outside, more inside). */
export const ArabicTexts = dynamic(() => import('./arabic-provider').then((file) => file.ArabicProvider))
export const ArabicProductTexts = dynamic(() => import('./arabic-product').then((file) => file.ArabicProduct))
