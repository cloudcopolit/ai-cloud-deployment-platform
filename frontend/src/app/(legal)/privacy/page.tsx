import { Legal, legalMetadata } from '@/components/public/legal'
import { PRIVACY } from '@/lib/legal/privacy'

export const metadata = legalMetadata(PRIVACY, '/privacy')

export default function PrivacyPage() {
  return <Legal text={PRIVACY} />
}
