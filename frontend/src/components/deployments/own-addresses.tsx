import { ExternalLink } from 'lucide-react'

/** Services visitors open directly, next to the address of the application. */
export function OwnAddresses({ addresses }: { addresses: Record<string, string> }) {
  const all = Object.entries(addresses)
  if (!all.length) return null
  return (
    <span className="flex basis-full flex-col">
      {all.map(([name, url]) => (
        <a
          key={name}
          href={url}
          target="_blank"
          rel="noreferrer"
          className="inline-flex min-h-6 items-center gap-1.5 text-sm text-primary underline-offset-4 hover:underline"
        >
          <span className="text-foreground">{name}</span>
          <span dir="ltr" className="font-mono break-all">
            {url}
          </span>
          <ExternalLink className="size-3.5 shrink-0" aria-hidden />
        </a>
      ))}
    </span>
  )
}
