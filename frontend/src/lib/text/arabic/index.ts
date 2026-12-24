import type { Dictionary } from '../say'
import { FROM_THE_API_INSIDE } from './from-the-api-inside'
import { OUTSIDE } from './outside'
import { PLAN } from './plan'
import { PRODUCT } from './product'
import { REPORT } from './report'

/**
 * Modern standard Arabic, as short as the English. Words we keep: plan الخطة (of a release), الباقة
 * (what a customer pays), environment البيئة, release الإصدار, deploy النشر, repository المستودع,
 * server الخادم, service الخدمة, container الحاوية. Pages
 * without Arabic (`hasArabic`) are named in Arabic where an Arabic page leads to them.
 */
export const ARABIC = { ...OUTSIDE, ...REPORT, ...PRODUCT, ...PLAN, ...FROM_THE_API_INSIDE } as const satisfies Dictionary
