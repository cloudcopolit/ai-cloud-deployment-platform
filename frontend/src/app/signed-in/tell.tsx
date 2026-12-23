'use client'

import { useEffect } from 'react'

import { CHANNEL } from '@/lib/session-gate'

export function TellTheOthers() {
  useEffect(() => {
    const channel = new BroadcastChannel(CHANNEL)
    channel.postMessage('signed-in')
    channel.close()
    window.close() // only works for a window that a page of ours opened
  }, [])
  return null
}
