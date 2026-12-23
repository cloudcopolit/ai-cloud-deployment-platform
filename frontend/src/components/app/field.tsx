import { useId } from 'react'
import { CircleAlert } from 'lucide-react'

import { Input } from '@/components/ui/input'
import { cn } from '@/lib/utils'
import { useText } from '#text'

type Control = { id: string; 'aria-describedby': string | undefined; 'aria-invalid': true | undefined }

/** Label, help and error of one control, connected for people who hear the page. */
export function Field({
  label,
  hint,
  error,
  optional = false,
  className,
  children
}: {
  label: string
  hint?: React.ReactNode
  error?: string
  optional?: boolean
  className?: string
  children: (control: Control) => React.ReactNode
}) {
  const t = useText()
  const id = useId()
  const describedBy = [hint ? `${id}-hint` : '', error ? `${id}-error` : ''].filter(Boolean).join(' ')
  return (
    <div className={cn('space-y-1.5', className)}>
      <label htmlFor={id} className="block text-sm font-medium">
        {label}
        {optional ? <span className="font-normal text-muted-foreground">{t(' (optional)')}</span> : null}
      </label>
      {children({ id, 'aria-describedby': describedBy || undefined, 'aria-invalid': error ? true : undefined })}
      {hint ? (
        <p id={`${id}-hint`} className="text-xs text-muted-foreground">
          {hint}
        </p>
      ) : null}
      {error ? (
        <p id={`${id}-error`} role="alert" className="flex items-start gap-1.5 text-xs text-destructive">
          <CircleAlert className="mt-px size-3.5 shrink-0" aria-hidden />
          {error}
        </p>
      ) : null}
    </div>
  )
}

/** A tick with its sentence; the whole line can be pressed. */
export function CheckboxField({ children, className, ...props }: React.ComponentProps<'input'>) {
  return (
    <label className={cn('flex min-h-6 items-start gap-2.5 text-sm', className)}>
      <input type="checkbox" className="mt-0.5 size-4 shrink-0 accent-primary" {...props} />
      <span>{children}</span>
    </label>
  )
}

export function NumberField({
  value,
  onChange,
  label,
  hint,
  ...limits
}: {
  label: string
  hint?: string
  value: number
  min: number
  max: number
  disabled?: boolean
  onChange: (value: number) => void
}) {
  return (
    <Field label={label} hint={hint}>
      {(control) => (
        <Input
          {...control}
          type="number"
          inputMode="numeric"
          required
          value={Number.isNaN(value) ? '' : value}
          onChange={(event) => onChange(event.target.valueAsNumber)}
          {...limits}
        />
      )}
    </Field>
  )
}

/** Something that can be turned on, with what it means under it. */
export function Option({
  title,
  text,
  checked,
  disabled,
  onChange
}: {
  title: string
  text: React.ReactNode
  checked: boolean
  disabled?: boolean
  onChange: (value: boolean) => void
}) {
  return (
    <CheckboxField checked={checked} disabled={disabled} onChange={(event) => onChange(event.target.checked)}>
      {title}
      <span className="block text-xs text-muted-foreground">{text}</span>
    </CheckboxField>
  )
}
