import dynamic from 'next/dynamic'

/** The server writes them into the page; the browser fetches their script only when a plan waits. */
export const WaitingPlans = dynamic(() => import('./waiting-plans').then((file) => file.WaitingPlans))
export const PlanInWords = dynamic(() => import('./waiting-plans').then((file) => file.PlanInWords))
