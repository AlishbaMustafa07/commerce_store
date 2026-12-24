import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import axios from 'axios'
import { money } from '../../shared/format'

const BLURB = {
  starter: 'For a new seller on a couple of channels.',
  growth: 'For a growing store selling in several places.',
  pro: 'For busy sellers with a large catalogue.',
  agency: 'For agencies running many client stores.',
}
const FEATURED = 'growth'

// The public plan list needs no sign-in, so this uses a plain request and not the app's authenticated client.
function usePublicPlans() {
  return useQuery({
    queryKey: ['public-plans'],
    queryFn: () => axios.get('/api/v1/public/plans/').then((r) => r.data),
    staleTime: 5 * 60 * 1000,
  })
}

export default function PlanCards() {
  const [interval, setInterval] = useState('monthly')
  const q = usePublicPlans()
  if (q.isLoading) return <p className="text-center text-slate-500">Loading plans…</p>
  if (q.isError) return <p className="text-center text-slate-500">Plans could not be loaded right now. Please try again in a moment.</p>
  const { plans, trial_days: trial } = q.data
  const price = (p) => Number(interval === 'yearly' ? p.price_yearly : p.price_monthly)
  return (
    <div>
      <div role="group" aria-label="Billing period" className="mb-8 flex justify-center gap-1">
        {['monthly', 'yearly'].map((i) => (
          <button key={i} aria-pressed={interval === i} onClick={() => setInterval(i)}
            className={`rounded-full px-5 py-1.5 text-sm font-medium transition ${interval === i ? 'bg-mocha text-white' : 'bg-white text-slate-600 ring-1 ring-slate-300 hover:bg-lavender'}`}>
            {i === 'monthly' ? 'Monthly' : 'Yearly'}
          </button>
        ))}
      </div>
      <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
        {plans.map((p) => (
          <div key={p.code} className={`flex flex-col rounded-2xl border bg-white p-6 shadow-sm ${p.code === FEATURED ? 'border-mocha ring-2 ring-lavender-deep' : 'border-slate-200'}`}>
            {p.code === FEATURED && <span className="mb-2 w-fit rounded-full bg-lavender px-3 py-0.5 text-xs font-semibold text-mocha-dark">Most popular</span>}
            <h3 className="text-lg font-semibold">{p.name}</h3>
            <p className="mt-1 min-h-10 text-sm text-slate-500">{BLURB[p.code] ?? ''}</p>
            <p className="mt-4 text-3xl font-semibold tracking-tight">{money(price(p), p.currency)}<span className="text-sm font-normal text-slate-500"> / {interval === 'yearly' ? 'year' : 'month'}</span></p>
            <ul className="mt-4 flex-1 space-y-2 text-sm text-slate-700">
              <li>✓ {p.max_channels} channel connections</li>
              <li>✓ {p.max_skus.toLocaleString()} SKUs</li>
              <li>✓ {p.max_users} team members</li>
              <li>✓ {p.ai_requests.toLocaleString()} AI requests a month</li>
            </ul>
            <Link to="/register" className="mt-6 rounded-md bg-mocha px-4 py-2 text-center text-sm font-medium text-white hover:bg-mocha-dark">Start {trial}-day free trial</Link>
          </div>
        ))}
      </div>
      <p className="mt-6 text-center text-sm text-slate-500">Every plan starts with a {trial}-day free trial. No card is needed to start. Cancel any time.</p>
    </div>
  )
}
