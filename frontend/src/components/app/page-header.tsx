/** The name of the page. Where it is stands above, in the bar that stays (Breadcrumb). */
export function PageHeader({
  title,
  description,
  actions
}: {
  title: React.ReactNode
  description?: React.ReactNode
  actions?: React.ReactNode
}) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
      <div className="min-w-0 space-y-1">
        <h1 className="flex flex-wrap items-center gap-x-3 gap-y-1 text-2xl font-semibold break-words">{title}</h1>
        {description ? <div className="max-w-prose text-base text-muted-foreground">{description}</div> : null}
      </div>
      {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
    </div>
  )
}
