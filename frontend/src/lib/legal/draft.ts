import type { ArticleSection } from '@/components/guide/article'

export type LegalText = { title: string; summary: string; sections: ArticleSection[] }

/**
 * Both texts are drafts. Before CloudPilot is offered to customers a lawyer reviews them, the words
 * in brackets are filled in, and this becomes the date they come into force.
 */
export const IN_FORCE_SINCE: string | null = null
export const DRAFT_OF = '23 December 2026'

export const COMPANY = '[company name, registration number and address]'
export const CONTACT = '[privacy and legal contact address]'
