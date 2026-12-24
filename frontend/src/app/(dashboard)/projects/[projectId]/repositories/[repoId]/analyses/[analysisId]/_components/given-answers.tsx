'use client'

import { useRouter } from 'next/navigation'
import { useState } from 'react'

import { Section } from '@/components/app/section'
import { ErrorState } from '@/components/app/states'
import { Button } from '@/components/ui/button'
import { apiFetch } from '@/lib/api/client'
import type { ApiFailure } from '@/lib/api/result'
import { AnalysisJobSchema, type AnalysisJob } from '@/lib/api/schemas'

/** Answers stay for later analyses of the repository, so there has to be a way to take them back. */
export function GivenAnswers({ job, basePath }: { job: AnalysisJob; basePath: string }) {
  const router = useRouter()
  const [failure, setFailure] = useState<ApiFailure | null>(null)
  const [busy, setBusy] = useState(false)
  const given = Object.entries(job.user_answers)
  if (!given.length) return null

  async function forget() {
    setBusy(true)
    const res = await apiFetch(`/repositories/${job.repository_id}/analyses`, AnalysisJobSchema, {
      method: 'POST',
      body: { branch: job.branch_name, commit_sha: job.commit_sha, keep_answers: false }
    })
    setBusy(false)
    if (!res.ok) return setFailure(res)
    router.push(`${basePath}/analyses/${res.data.id}`)
  }

  return (
    <Section
      id="answers"
      title="What you told us"
      aside={
        <Button variant="outline" size="sm" onClick={forget} disabled={busy}>
          {busy ? 'Starting…' : 'Analyze again without these'}
        </Button>
      }
    >
      <dl className="divide-y rounded-xl border">
        {given.map(([question, answer]) => (
          <div key={question} className="flex flex-wrap justify-between gap-x-6 gap-y-1 px-4 py-3 text-sm">
            <dt className="font-mono break-all text-muted-foreground">{question}</dt>
            <dd className="font-medium break-all">{answer}</dd>
          </div>
        ))}
      </dl>
      {failure ? <ErrorState failure={failure} /> : null}
    </Section>
  )
}
