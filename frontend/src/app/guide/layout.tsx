import { PublicPage } from '@/components/public/frame'

export default function GuideLayout({ children }: { children: React.ReactNode }) {
  return <PublicPage here="/guide">{children}</PublicPage>
}
