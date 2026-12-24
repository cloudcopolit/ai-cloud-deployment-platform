import { AlertTriangle, CloudOff, Info, Lock, SearchX, ShieldAlert } from 'lucide-react'
import type { ApiFailure } from '@/lib/api/result'
import type { Plain } from '@/lib/text/say'
import { useText } from '#text'
import { Written } from './written'

const FAILURE_COPY: Record<ApiFailure['kind'], { title: Plain; Icon: typeof Info }> = {
  offline: { title: 'No answer', Icon: CloudOff },
  unauthenticated: { title: 'Your session has ended', Icon: Lock },
  forbidden: { title: 'Your role does not allow this', Icon: ShieldAlert },
  not_found: { title: 'Not found', Icon: SearchX },
  refused: { title: 'Not possible yet', Icon: Info },
  invalid: { title: 'Unexpected response', Icon: AlertTriangle },
  error: { title: 'Something went wrong', Icon: AlertTriangle }
}

/** Renders an API failure honestly: what happened and the safe message from the server. */
export function ErrorState({ failure, action }: { failure: ApiFailure; action?: React.ReactNode }) {
  const t = useText()
  const { title, Icon } =
    failure.code === 'PLAN_LIMIT_REACHED' ? { title: 'Your plan is full' as const, Icon: Info } : FAILURE_COPY[failure.kind]
  return (
    <div role="alert" className="rounded-xl border border-destructive/50 p-4">
      <div className="flex items-start gap-3">
        <Icon className="mt-0.5 size-5 shrink-0 text-destructive" aria-hidden />
        <div className="min-w-0 space-y-1">
          <p className="font-medium">{t(title)}</p>
          {/* the API speaks English; what is known here is said in the language of the page */}
          <Written as="p" text={t.known(failure.message)} className="text-sm text-muted-foreground" />
          <p dir="ltr" className="w-fit font-mono text-xs text-muted-foreground">
            {failure.code}
            {failure.status ? ` · HTTP ${failure.status}` : ''}
          </p>
          {action ? <div className="pt-2">{action}</div> : null}
        </div>
      </div>
    </div>
  )
}

export function EmptyState({ title, children, action }: { title: string; children?: React.ReactNode; action?: React.ReactNode }) {
  return (
    <div className="rounded-xl border border-dashed p-8 text-center">
      <p className="font-medium">{title}</p>
      {children ? <div className="mx-auto mt-1 max-w-prose text-sm text-muted-foreground">{children}</div> : null}
      {action ? <div className="mt-4 flex justify-center">{action}</div> : null}
    </div>
  )
}

const NOTICE_STYLES = {
  info: 'border-info/50 [&_svg]:text-info',
  warning: 'border-warning/60 [&_svg]:text-warning',
  success: 'border-success/60 [&_svg]:text-success'
} as const

export function Notice({
  tone = 'info',
  title,
  children
}: {
  tone?: keyof typeof NOTICE_STYLES
  title: React.ReactNode
  children?: React.ReactNode
}) {
  const Icon = tone === 'warning' ? AlertTriangle : Info
  return (
    <div className={`rounded-xl border p-4 ${NOTICE_STYLES[tone]}`}>
      <div className="flex items-start gap-3">
        <Icon className="mt-0.5 size-4 shrink-0" aria-hidden />
        <div className="space-y-1 text-sm">
          <p className="font-medium text-foreground">{title}</p>
          {children ? <div className="text-muted-foreground">{children}</div> : null}
        </div>
      </div>
    </div>
  )
}
