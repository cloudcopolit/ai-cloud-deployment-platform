'use client'

import { useId } from 'react'

import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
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
  const required = q.required ? <span className="text-destructive"> (required)</span> : null

  if (!q.options.length) {
    return (
      <div className="space-y-1.5">
        <Label htmlFor={id}>
          <span>
            {q.question}
            {required}
          </span>
        </Label>
        <Input
          id={id}
          required={q.required}
          maxLength={255}
          value={value}
          onChange={(event) => onChange(event.target.value)}
        />
      </div>
    )
  }

  return (
    <fieldset className="space-y-2">
      <legend className="text-sm font-medium">
        {q.question}
        {required}
      </legend>
      <div className="grid gap-2 sm:grid-cols-2">
        {q.options.map((option) => (
          <label
            key={option.value}
            className={cn(
              'flex cursor-pointer items-start gap-2 rounded-xl border p-3 text-sm has-focus-visible:ring-3 has-focus-visible:ring-ring/50',
              value === option.value ? 'border-primary bg-primary/5' : 'hover:bg-muted/40'
            )}
          >
            <input
              type="radio"
              name={id}
              className="mt-0.5"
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
