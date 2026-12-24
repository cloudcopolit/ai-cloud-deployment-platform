'use client'

import { useEffect, useState } from 'react'

import { CopyButton } from '@/components/app/copy-button'
import { Disclosure } from '@/components/app/disclosure'
import { Field } from '@/components/app/field'
import { ErrorState } from '@/components/app/states'
import { Select } from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { apiFetch } from '@/lib/api/client'
import type { ApiFailure } from '@/lib/api/result'
import { ArchitectureTemplateSchema, type ArchitectureTemplate } from '@/lib/api/schemas'

const FORMATS = [
  { id: 'cloudformation', label: 'CloudFormation' },
  { id: 'sam', label: 'AWS SAM' },
  { id: 'terraform', label: 'Terraform' },
  { id: 'ansible', label: 'Ansible' }
]

/** A design CloudPilot only draws: a template to start from. */
export function TemplateToStartFrom({ architectureId, versionNumber }: { architectureId: string; versionNumber: number }) {
  const [format, setFormat] = useState('cloudformation')
  const [network, setNetwork] = useState('managed')
  const [template, setTemplate] = useState<ArchitectureTemplate | null>(null)
  const [failure, setFailure] = useState<ApiFailure | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    apiFetch(
      `/architectures/${architectureId}/versions/${versionNumber}/template?format=${format}&network_mode=${network}`,
      ArchitectureTemplateSchema,
      { signal: controller.signal }
    )
      .then((result) => {
        setFailure(result.ok ? null : result)
        if (result.ok) setTemplate(result.data)
      })
      .catch(() => undefined) // another format was chosen meanwhile
    return () => controller.abort()
  }, [architectureId, versionNumber, format, network])

  return (
    <div className="space-y-4">
      <p className="max-w-prose text-sm text-muted-foreground">
        CloudPilot does not deploy this design. Here it is as a template to start from.
      </p>
      {template ? (
        <div className="grid max-w-xl gap-4 sm:grid-cols-2">
          <Field label="Format">
            {(control) => (
              <Select {...control} value={format} onChange={(event) => setFormat(event.target.value)}>
                {FORMATS.map((one) => (
                  <option key={one.id} value={one.id}>
                    {one.label}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <Field label="Network">
            {(control) => (
              <Select {...control} value={network} onChange={(event) => setNetwork(event.target.value)}>
                <option value="managed">A new one</option>
                <option value="external">One you have</option>
              </Select>
            )}
          </Field>
        </div>
      ) : null}
      {failure ? <ErrorState failure={failure} /> : null}
      {template ? (
        <Disclosure
          title="Template and commands"
          count={template.validation.valid ? undefined : 'with mistakes: check it before you use it'}
        >
          <div className="space-y-3 pt-2">
            <figure className="overflow-hidden rounded-xl border">
              <figcaption className="flex items-center justify-between border-b bg-muted ps-3.5 pe-1.5 text-xs text-muted-foreground">
                <span>Template</span>
                <CopyButton text={template.template_yaml} what="this text" />
              </figcaption>
              <pre
                tabIndex={0}
                dir="ltr"
                aria-label="Generated infrastructure template"
                className="max-h-96 overflow-auto p-3.5 font-mono text-[0.8125rem] leading-5"
              >
                {template.template_yaml}
              </pre>
            </figure>
            <ol className="space-y-2">
              {template.deploy_commands.map((command) => (
                <li key={command} className="flex items-start justify-between gap-2 rounded-xl border ps-3.5 pe-1.5">
                  <code dir="ltr" className="min-w-0 py-2 font-mono text-[0.8125rem] leading-5 break-all">
                    {command}
                  </code>
                  <CopyButton text={command} what="this command" />
                </li>
              ))}
            </ol>
          </div>
        </Disclosure>
      ) : failure ? null : (
        <Skeleton className="h-10 w-full rounded-xl" />
      )}
    </div>
  )
}
