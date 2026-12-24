import { useState } from 'react'
import { Link } from 'react-router-dom'
import PublicLayout from '../PublicLayout'
import { Field, input } from '../../../shared/components/ui'
import { FEE_PRESETS, breakEvenPrice, margin } from './marginMath'

const money = (n) => new Intl.NumberFormat(undefined, { style: 'currency', currency: 'USD' }).format(n)

export default function MarginCalculatorPage() {
  const [v, setV] = useState({ price: '29.99', cost: '10', shipping: '3', feePercent: '15', fixedFee: '0', adPercent: '0', target: '0' })
  const [preset, setPreset] = useState('amazon')
  const set = (k) => (e) => setV((s) => ({ ...s, [k]: e.target.value }))
  const pick = (id) => {
    const p = FEE_PRESETS.find((x) => x.id === id)
    setPreset(id)
    if (id !== 'custom') setV((s) => ({ ...s, feePercent: String(p.percent), fixedFee: String(p.fixed) }))
  }
  const r = margin(v)
  const be = breakEvenPrice({ ...v, targetProfit: v.target })
  const loss = r.profit < 0
  const num = (k, label, hint) => (
    <Field label={label}>
      <input aria-label={label} className={input} type="number" min="0" step="0.01" inputMode="decimal" value={v[k]} onChange={set(k)} />
      {hint && <span className="mt-1 block text-xs text-slate-500">{hint}</span>}
    </Field>
  )
  return (
    <PublicLayout>
      <section className="mx-auto max-w-5xl px-4 pt-14">
        <Link to="/tools" className="text-sm text-slate-500 hover:text-mocha">← Free tools</Link>
        <h1 className="mt-2 text-3xl font-semibold tracking-tight text-mocha-dark">Margin calculator</h1>
        <p className="mt-2 max-w-2xl text-slate-600">See what you really keep from one sale after the channel's fees, advertising, product cost and shipping.</p>
        <div className="mt-8 grid gap-6 lg:grid-cols-2">
          <div className="space-y-4 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
            <Field label="Channel fees">
              <select aria-label="Channel fees" className={input} value={preset} onChange={(e) => pick(e.target.value)}>
                {FEE_PRESETS.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
              </select>
              <span className="mt-1 block text-xs text-slate-500">Typical rates only. Check your own fee schedule and edit the numbers below.</span>
            </Field>
            <div className="grid grid-cols-2 gap-4">
              {num('price', 'Selling price ($)')}
              {num('cost', 'Item cost ($)')}
              {num('shipping', 'Shipping you pay ($)')}
              {num('adPercent', 'Advertising (% of price)')}
              {num('feePercent', 'Fee (% of price)')}
              {num('fixedFee', 'Fixed fee per sale ($)')}
            </div>
            {num('target', 'Profit you want per sale ($)', 'Used for the lowest-price result.')}
          </div>
          <div className="space-y-4">
            <div className={`rounded-2xl p-6 shadow-sm ${loss ? 'bg-red-50 ring-1 ring-red-200' : 'bg-gradient-to-br from-mocha-dark to-mocha text-white'}`} aria-live="polite">
              <p className={`text-xs font-semibold uppercase tracking-widest ${loss ? 'text-red-700' : 'text-lavender/80'}`}>Profit per sale</p>
              <p className={`mt-1 text-4xl font-semibold ${loss ? 'text-red-700' : ''}`} data-testid="profit">{money(r.profit)}</p>
              <p className={`mt-1 text-sm ${loss ? 'text-red-700' : 'text-slate-200'}`}>{r.marginPercent}% margin · {r.markupPercent}% markup on cost</p>
              {loss && <p className="mt-3 text-sm font-medium text-red-800">You lose money at this price.</p>}
            </div>
            <dl className="divide-y divide-slate-100 rounded-2xl border border-slate-200 bg-white text-sm shadow-sm">
              {[['Channel fees', r.fees], ['Advertising', r.ads], ['Item cost + shipping', r.costs]].map(([k, n]) => (
                <div key={k} className="flex justify-between px-5 py-3"><dt className="text-slate-600">{k}</dt><dd className="font-medium">{money(n)}</dd></div>
              ))}
              <div className="flex justify-between bg-lavender/50 px-5 py-3"><dt className="font-medium text-mocha-dark">Lowest price for your target</dt><dd className="font-semibold">{be === null ? 'Not possible' : money(be)}</dd></div>
            </dl>
            {be === null && <p className="text-sm text-slate-500">Fees and advertising take 100% or more of the price, so no price can make a profit.</p>}
          </div>
        </div>
        <div className="mt-12 rounded-2xl bg-lavender/60 p-6 text-sm text-mocha-dark">
          Want this for every product you sell, updated from real orders? <Link className="font-semibold underline" to="/register">Start your free trial</Link>.
        </div>
      </section>
    </PublicLayout>
  )
}
