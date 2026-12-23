import { PublicPage } from '@/components/landing/public-page'

export default function GuideLayout({ children }: { children: React.ReactNode }) {
  return <PublicPage link={{ href: '/guide', label: 'Guide' }}>{children}</PublicPage>
}
