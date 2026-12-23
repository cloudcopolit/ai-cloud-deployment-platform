import { ClockProvider } from '@/components/app/time'

export default function PublicLayout({ children }: { children: React.ReactNode }) {
  return <ClockProvider at={new Date().toISOString()}>{children}</ClockProvider>
}
