import type { Dictionary } from '../say'
import { FROM_THE_API } from './from-the-api'
import { PEOPLE } from './people'
import { PRICES } from './prices'
import { PUBLIC } from './public'
import { REPORT } from './report'
import { SHARED } from './shared'

/**
 * Modern standard Arabic, as short as the English. Words we keep: plan الخطة (of a release), الباقة
 * (what a customer pays), environment البيئة, release الإصدار, deploy النشر, repository المستودع,
 * server الخادم, service الخدمة, container الحاوية. Names on buttons of the product stay English
 * for as long as the product does.
 */
export const ARABIC = { ...SHARED, ...PUBLIC, ...PRICES, ...PEOPLE, ...REPORT, ...FROM_THE_API } as const satisfies Dictionary
