'use client'

import dynamic from 'next/dynamic'

import { Skeleton } from '@/components/ui/skeleton'

/** The editor is the largest part of the page and most people only read: it is loaded afterwards. */
export const InteractiveArchitectureWorkspace = dynamic(
  () => import('./interactive-editor').then((module) => module.InteractiveArchitectureWorkspace),
  { ssr: false, loading: () => <Skeleton className="h-96 w-full rounded-2xl" /> }
)
