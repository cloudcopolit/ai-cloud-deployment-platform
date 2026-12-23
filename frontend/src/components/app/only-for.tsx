/** On an AWS account or a server that belongs to one client. */
export function OnlyFor({ client }: { client: string | null }) {
  if (!client) return null
  return (
    <p className="text-sm text-muted-foreground">
      Only for projects of <bdi className="font-medium text-foreground">{client}</bdi>.
    </p>
  )
}
