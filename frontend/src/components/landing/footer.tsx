import Link from 'next/link'

export function Footer() {
  return (
    <footer className="border-t py-12">
      <div className="mx-auto flex max-w-7xl flex-col items-center justify-between gap-4 px-4 sm:flex-row sm:px-6 lg:px-8">
        <p className="text-sm text-muted-foreground">
          © 2026 CloudPilot. All rights reserved
        </p>
        <div className="flex gap-6 text-sm text-muted-foreground">
          <Link href="/privacy" className="hover:text-foreground transition-colors">
            Privacy policy
          </Link>
          <Link href="/terms" className="hover:text-foreground transition-colors">
            Terms of service
          </Link>
          <Link href="/guide" className="hover:text-foreground transition-colors">
            Guide
          </Link>
        </div>
      </div>
    </footer>
  )
}
