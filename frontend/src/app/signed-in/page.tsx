import { Logo } from '@/components/brand/logo'
import { TellTheOthers } from './tell'

export const metadata = { title: 'Signed in', robots: { index: false } }

/** The end of a second sign-in in a small window: the page behind it goes on. */
export default function SignedInPage() {
  return (
    <main className="mx-auto flex min-h-svh max-w-sm flex-col justify-center gap-4 p-6">
      <Logo className="h-7 self-start" />
      <h1 className="text-lg font-semibold">You are signed in</h1>
      <p className="text-sm text-muted-foreground">Your page goes on where it was. You can close this window.</p>
      <TellTheOthers />
    </main>
  )
}
