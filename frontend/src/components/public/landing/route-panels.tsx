'use client'

import { Undo2 } from 'lucide-react'
import { useId, useState } from 'react'

import { useMovedRows } from '@/components/motion/use-moved-rows'
import type { Plain } from '@/lib/text/say'
import { classes } from '@/lib/classes'
import { useText } from '#text'

/* The pictures beside the four stops. Code stays from left to right in every language. */

const CARD = 'overflow-hidden rounded-xl border bg-card'
/** The outline button of the product, without the script that lets others restyle it. */
export const SMALL_BUTTON =
  'inline-flex h-(--control-md) items-center gap-1.5 rounded-md border bg-background px-3 text-sm font-medium hover:bg-accent'

export function Repair() {
  return (
    <div dir="ltr" className={CARD}>
      <pre tabIndex={0} className="overflow-x-auto p-5 font-mono text-sm leading-7">
        <span className="text-muted-foreground">worker/main.py, line 12</span>
        {'\n\n'}
        <span className="block text-destructive">- host = &quot;db&quot;</span>
        <span className="block text-success">+ host = os.environ.get(&quot;DB_HOST&quot;, &quot;db&quot;)</span>
      </pre>
    </div>
  )
}

const FILES: Record<string, [module: string, rows: [string, string][]]> = {
  'network.tf': ['network', [['name', '"shop"'], ['private_subnets', '2'], ['open_ports', '[]']]],
  'services.tf': ['services', [['image', 'var.images["api"]'], ['cpu', '256'], ['min_tasks', '1']]],
  'data.tf': ['database', [['engine', '"postgres"'], ['max_storage_gb', '50'], ['public', 'false']]],
  'edge.tf': ['edge', [['https', 'true'], ['site', 'module.site.bucket'], ['api', 'module.services.url']]]
} // prettier-ignore

export function CodeToKeep() {
  const t = useText()
  const group = useId()
  const [open, setOpen] = useState('data.tf')
  const [name, rows] = FILES[open]
  return (
    <div dir="ltr" className={CARD}>
      <fieldset className="relative flex overflow-x-auto border-b px-2">
        <legend className="sr-only">{t('Example')}</legend>
        {Object.keys(FILES).map((file) => (
          <label
            key={file}
            className="relative -mb-px inline-flex min-h-11 shrink-0 cursor-pointer items-center border-b-2 border-transparent px-3 font-mono text-sm text-muted-foreground hover:text-foreground has-checked:border-foreground has-checked:text-foreground has-focus-visible:outline-2 has-focus-visible:outline-offset-[-3px] has-focus-visible:outline-ring"
          >
            <input type="radio" name={group} checked={file === open} onChange={() => setOpen(file)} className="sr-only" />
            {file}
          </label>
        ))}
      </fieldset>
      <pre tabIndex={0} className="overflow-x-auto p-5 font-mono text-sm leading-7">
        <span className="text-info">module</span> &quot;{name}&quot; {'{'}
        {[['source', `"./modules/${name}"`], ...rows].map(([key, value]) => (
          <span key={key} className="block">
            {'  '}
            {key.padEnd(16)}= <span className="text-accent-strong">{value}</span>
          </span>
        ))}
        {'}'}
      </pre>
      <p dir="auto" className="px-5 pb-3 text-end text-xs text-muted-foreground">
        {t('Example')}
      </p>
    </div>
  )
}

export function OnePlan() {
  const t = useText()
  const facts: [Plain, React.ReactNode][] = [
    ['Stored data deleted', t('None')],
    ['Monthly budget', t('Within the limit')],
    ['Plan', <bdi key="hash" dir="ltr" className="font-mono text-[0.9375rem]">sha256 9f2c…41ab</bdi>],
    ['Approved by', <span key="who" className="text-accent-strong">{t('You, for this plan only')}</span>]
  ] // prettier-ignore
  return (
    <dl className={classes(CARD, 'divide-y px-6 py-2')}>
      {facts.map(([name, value]) => (
        <div key={name} className="flex flex-wrap justify-between gap-x-4 gap-y-1 py-3.5">
          <dt className="text-muted-foreground">{t(name)}</dt>
          <dd className="font-medium">{value}</dd>
        </div>
      ))}
    </dl>
  )
}

export function WayBack() {
  const t = useText()
  const [order, setOrder] = useState(['8c21f4e', '51d90b7'])
  const rows = useMovedRows<HTMLUListElement>(order.join())
  return (
    <ul ref={rows} className={classes(CARD, 'relative divide-y')}>
      {order.map((commit, i) => (
        <li key={commit} data-row={commit} className="flex min-h-18 flex-wrap items-center gap-x-3.5 gap-y-2 px-5 py-4">
          <span
            aria-hidden
            className={classes(
              'size-2.5 rounded-full border',
              i ? 'border-border-strong' : 'border-accent-strong bg-accent-strong'
            )}
          />
          <bdi dir="ltr" className="font-mono text-[0.9375rem]">
            {commit}
          </bdi>
          <span className={classes('flex-1', i > 0 && 'text-muted-foreground')}>
            {i ? t('The release before') : t('Running now')}
          </span>
          {i ? (
            <button type="button" onClick={() => setOrder([order[1], order[0]])} className={SMALL_BUTTON}>
              <Undo2 aria-hidden className="size-4 rtl:-scale-x-100" />
              {t('Bring it back')}
            </button>
          ) : (
            <span className="text-muted-foreground">{t('3 of 3 healthy')}</span>
          )}
        </li>
      ))}
    </ul>
  )
}
