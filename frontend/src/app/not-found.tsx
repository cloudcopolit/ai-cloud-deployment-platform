import Link from 'next/link'

import { Logo } from '@/components/brand/logo'
import { buttonVariants } from '@/components/ui/button'

export const metadata = { title: 'Not found' }

export default function NotFound() {
  return (
    <main id="main" className="mx-auto flex min-h-svh max-w-md flex-col justify-center gap-5 p-6">
      <Logo className="h-7 self-start" />
      <div className="space-y-2">
        <h1 className="text-2xl font-semibold">There is no such page</h1>
        <p className="text-muted-foreground">
          The address may be old, or it belongs to a team you are not in. Whoever sent it to you can check.
        </p>
      </div>
      <div className="flex flex-wrap gap-2">
        <Link href="/dashboard" className={buttonVariants()}>
          To the overview
        </Link>
        <Link href="/guide" className={buttonVariants({ variant: 'outline' })}>
          Open the guide
        </Link>
      </div>
    </main>
  )
}
