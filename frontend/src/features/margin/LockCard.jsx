import { Link } from 'react-router-dom'

const POINTS = ['Profit by channel and by SKU', 'Product costs, fees and refunds in one place', 'Price and stock updates']

const Check = () => (
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className="h-5 w-5 shrink-0 text-green-600" aria-hidden="true">
    <circle cx="12" cy="12" r="9" /><path d="M8 12l3 3 5-6" />
  </svg>
)

// Shown instead of a paid feature once the workspace's plan has ended.
export default function LockCard({ feature }) {
  return (
    <div className="mx-auto max-w-2xl rounded-2xl bg-white p-8 text-center shadow-xl shadow-slate-900/10">
      <span className="mx-auto grid h-16 w-16 place-items-center rounded-2xl bg-orange-50 text-orange-500">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" className="h-7 w-7" aria-hidden="true">
          <rect x="5" y="11" width="14" height="10" rx="2" /><path d="M8 11V7a4 4 0 018 0v4" />
        </svg>
      </span>
      <h1 className="mt-6 text-2xl font-bold">Choose a plan to use {feature}</h1>
      <p className="mt-3 text-slate-600">Your free trial has ended. Your data is safe: pick a plan to carry on where you left off.</p>
      <ul className="mx-auto mt-6 inline-block space-y-2 text-left">
        {POINTS.map((p) => <li key={p} className="flex items-center gap-2"><Check />{p}</li>)}
      </ul>
      <Link to="/settings" className="mx-auto mt-7 block max-w-sm rounded-lg bg-slate-900 px-6 py-3 font-semibold text-white transition hover:bg-slate-700">Choose your plan</Link>
    </div>
  )
}
