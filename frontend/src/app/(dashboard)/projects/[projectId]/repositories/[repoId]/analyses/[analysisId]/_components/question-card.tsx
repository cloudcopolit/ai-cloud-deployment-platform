'use client'

import { useId } from 'react'

import { Field } from '@/components/app/field'
import { Input } from '@/components/ui/input'
import type { Question } from '@/lib/api/schemas'
import { cn } from '@/lib/utils'

/** One thing only a person knows: a choice when the accepted answers are known, else a free answer. */
export function QuestionCard({
  question: q,
  value,
  onChange
}: {
  question: Question
  value: string
  onChange: (value: string) => void
}) {
  const id = useId()

  if (!q.options.length) {
    return (
      <Field label={q.question} optional={!q.required}>
        {(control) => (
          <Input
            {...control}
            required={q.required}
            maxLength={255}
            value={value}
            onChange={(event) => onChange(event.target.value)}
          />
        )}
      </Field>
    )
  }

  return (
    <fieldset className="space-y-2">
      <legend className="text-sm font-medium">
        {q.question}
        {q.required ? null : <span className="font-normal text-muted-foreground"> (optional)</span>}
      </legend>
      <div className="grid gap-2 sm:grid-cols-2">
        {q.options.map((option) => (
          <label
            key={option.value}
            className={cn(
              'flex cursor-pointer items-start gap-2 rounded-xl border p-3 text-sm has-focus-visible:ring-3 has-focus-visible:ring-ring/50',
              value === option.value ? 'border-primary bg-secondary' : 'hover:bg-muted'
            )}
          >
            <input
              type="radio"
              name={id}
              className="mt-0.5 size-4 shrink-0 accent-primary"
              required={q.required}
              checked={value === option.value}
              onChange={() => onChange(option.value)}
            />
            {option.label}
          </label>
        ))}
      </div>
    </fieldset>
  )
}
