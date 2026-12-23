import { Legal, legalMetadata } from '@/components/landing/legal'
import { TERMS } from '@/lib/legal/terms'

export const metadata = legalMetadata(TERMS, '/terms')

export default function TermsPage() {
  return <Legal text={TERMS} />
}
