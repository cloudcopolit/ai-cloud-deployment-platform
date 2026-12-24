'use client'

import dynamic from 'next/dynamic'

import { Skeleton } from '@/components/ui/skeleton'

/* Below the fold and only for people who change a design: its code comes when the page is there. */
const loading = () => <Skeleton className="h-40 w-full rounded-xl" />

export const DesignEditor = dynamic(() => import('./editor').then((m) => m.DesignEditor), { ssr: false, loading })
export const TemplateToStartFrom = dynamic(() => import('./take-it').then((m) => m.TemplateToStartFrom), { ssr: false, loading })
