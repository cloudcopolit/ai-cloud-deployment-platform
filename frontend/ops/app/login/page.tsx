import { Logo } from '@/components/brand/logo'
import { Button } from '@/components/ui/button'

export const metadata = { title: 'Sign in' }

const REASONS: Record<string, string> = {
  github_failed: 'GitHub did not finish the sign-in. Try again.',
  app_not_allowed: 'The organization has not allowed this application yet. An owner of it can.',
  not_a_member: 'This GitHub account is not a member of our organization.',
  two_factor: 'Turn on two-factor authentication on GitHub first, then try again.',
  not_staff: 'This account is not on the list of staff. A superadmin can add it.'
}

export default async function SignIn({ searchParams }: { searchParams: Promise<{ error?: string }> }) {
  const { error } = await searchParams
  return (
    <main className="mx-auto flex min-h-screen max-w-md flex-col justify-center gap-6 p-6">
      <Logo className="h-8 self-start" priority />
      <div className="space-y-2">
        <h1 className="text-2xl font-semibold">Operations</h1>
        <p className="text-muted-foreground">
          For staff. You sign in with GitHub, as a member of our organization with two-factor authentication.
        </p>
      </div>
      {error ? (
        <p role="alert" className="rounded-xl border border-destructive/50 p-3 text-sm">
          {REASONS[error] ?? 'The sign-in failed. Try again.'}
        </p>
      ) : null}
      <Button asChild size="lg">
        {/* leaves this site, so it is not a link of the application */}
        <a href="/api/auth/login">Sign in with GitHub</a>
      </Button>
      <p className="text-sm text-muted-foreground">
        What you do here is kept in a log that nobody can change. What touches a customer is in the customer’s log too.
      </p>
    </main>
  )
}
