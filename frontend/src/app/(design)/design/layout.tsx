import { notFound } from 'next/navigation'

import { ClockProvider } from '@/components/app/time'
import { Frame } from './_components/frame'
import { NOW } from './_data/examples'
import './tokens.css'

export const metadata = { title: 'Design prototype', robots: { index: false, follow: false } }

/** Pages for the review of the design, with invented data. They exist only where somebody asks for them. */
export default function DesignLayout({ children }: { children: React.ReactNode }) {
  if (process.env.DESIGN_PREVIEW !== 'true') notFound()
  return (
    <ClockProvider at={NOW} fixed>
      <Frame>{children}</Frame>
    </ClockProvider>
  )
}
