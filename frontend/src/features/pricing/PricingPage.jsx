import { useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, errorMessage } from '../../shared/api/client'
import { useAuth } from '../../shared/auth/AuthContext'
import { Badge, ErrorText, Field, btn, btnGhost, input } from '../../shared/components/ui'
import JobResults from '../../shared/components/JobResults'
import { when } from '../../shared/format'

const NAME = { ebay: 'eBay', amazon: 'Amazon', bestbuy: 'Best Buy', shopify: 'Shopify', woocommerce: 'WooCommerce' }
const SOURCE = { manual: 'Manual', rule: 'Price rule', repricer: 'Repricer', csv: 'CSV', override: 'Override below minimum' }

export default function PricingPage() {
  const { workspace, canEdit } = useAuth()
  const [job, setJob] = useState(null)
  const accounts = useQuery({
    queryKey: ['channels', workspace.id],
    queryFn: () => api.get('/channels/').then((r) => r.data.results),
  })
  return (
    <section className="space-y-6">
      <h1 className="text-2xl font-semibold">Pricing</h1>
      <RepricerSwitch canEdit={canEdit} />
      {job && <JobResults jobId={job.id} title={job.title} onClose={() => setJob(null)} refresh={['price-changes', 'price-rules']} />}
      <Rules accounts={accounts.data ?? []} canEdit={canEdit} onJob={setJob} />
      {canEdit && <PriceImport onJob={setJob} />}
      <PriceLog />
    </section>
  )
}

function RepricerSwitch({ canEdit }) {
  const qc = useQueryClient()
  const state = useQuery({ queryKey: ['repricer'], queryFn: () => api.get('/repricer/pause/').then((r) => r.data) })
  const toggle = useMutation({
    mutationFn: (paused) => api.post('/repricer/pause/', { paused }).then((r) => r.data),
    onSuccess: (d) => qc.setQueryData(['repricer'], d),
  })
  const paused = state.data?.paused
  return (
    <div className="flex items-center justify-between rounded border border-slate-200 bg-white p-4">
      <div>
        <h2 className="font-semibold">Amazon repricer</h2>
        <p className="text-sm text-slate-600">
          {paused ? 'Paused: no prices are being changed automatically.' : 'Running: prices move between your minimum and maximum, never below the minimum.'}
        </p>
      </div>
      <div className="flex items-center gap-3">
        {state.isSuccess && <Badge tone={paused ? 'amber' : 'green'}>{paused ? 'Paused' : 'Running'}</Badge>}
        {canEdit && state.isSuccess && (
          <button className={paused ? btn : btnGhost} disabled={toggle.isPending} onClick={() => toggle.mutate(!paused)}>
            {paused ? 'Resume all repricing' : 'Pause all repricing'}
          </button>
        )}
      </div>
    </div>
  )
}

const blank = { channel_account: '', adjustment: 'none', adjustment_value: '0', rounding: 'none', minimum: '', maximum: '', fee_percent: '0', fixed_fee: '0', target_margin: '0', repricer_enabled: false, repricer_step: '0.01', ignore_sellers: '', ignore_amazon: false }

function Rules({ accounts, canEdit, onJob }) {
  const qc = useQueryClient()
  const rules = useQuery({ queryKey: ['price-rules'], queryFn: () => api.get('/price-rules/').then((r) => r.data.results) })
  const [form, setForm] = useState(null)
  const [error, setError] = useState('')
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.type === 'checkbox' ? e.target.checked : e.target.value }))
  const account = accounts.find((a) => a.id === Number(form?.channel_account))
  const save = useMutation({
    mutationFn: () => {
      const body = { ...form, channel_account: Number(form.channel_account), minimum: form.minimum || null, maximum: form.maximum || null,
        ignore_sellers: form.ignore_sellers.split(',').map((s) => s.trim()).filter(Boolean) }
      return api.post('/price-rules/', body)
    },
    onSuccess: () => { setForm(null); setError(''); qc.invalidateQueries({ queryKey: ['price-rules'] }) },
    onError: (e) => setError(errorMessage(e)),
  })
  const remove = useMutation({ mutationFn: (id) => api.delete(`/price-rules/${id}/`), onSuccess: () => qc.invalidateQueries({ queryKey: ['price-rules'] }) })
  const apply = useMutation({
    mutationFn: (rule) => api.post(`/price-rules/${rule.id}/apply/`).then((r) => ({ id: r.data.job_id, title: `Applying the ${NAME[rule.channel]} price rule` })),
    onSuccess: onJob,
    onError: (e) => setError(errorMessage(e)),
  })
  const byId = Object.fromEntries(accounts.map((a) => [a.id, a]))
  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <h2 className="font-semibold">Price rules</h2>
        {canEdit && !form && <button className={btn} onClick={() => setForm(blank)}>New rule</button>}
      </div>
      {form && (
        <form className="space-y-3 rounded border border-slate-200 bg-white p-4" onSubmit={(e) => { e.preventDefault(); setError(''); save.mutate() }}>
          <Field label="Channel">
            <select className={input} required value={form.channel_account} onChange={set('channel_account')}>
              <option value="">Choose…</option>
              {accounts.map((a) => <option key={a.id} value={a.id}>{NAME[a.channel]} · {a.name || a.external_key}</option>)}
            </select>
          </Field>
          <div className="grid gap-3 sm:grid-cols-3">
            <Field label="Price from master price">
              <select className={input} value={form.adjustment} onChange={set('adjustment')}>
                <option value="none">Same as master price</option>
                <option value="fixed">Add or subtract an amount</option>
                <option value="percent">Add or subtract a percentage</option>
              </select>
            </Field>
            <Field label={form.adjustment === 'percent' ? 'Percentage (negative lowers)' : 'Amount (negative lowers)'}>
              <input className={input} type="number" step="0.01" disabled={form.adjustment === 'none'} value={form.adjustment_value} onChange={set('adjustment_value')} />
            </Field>
            <Field label="Rounding">
              <select className={input} value={form.rounding} onChange={set('rounding')}>
                <option value="none">No rounding</option>
                <option value="99">End in .99</option>
                <option value="95">End in .95</option>
                <option value="whole">Nearest whole number</option>
              </select>
            </Field>
          </div>
          <p className="text-sm font-medium">Minimum price: no price on this channel goes below it</p>
          <div className="grid gap-3 sm:grid-cols-4">
            <Field label="Minimum price"><input className={input} type="number" min="0" step="0.01" value={form.minimum} onChange={set('minimum')} /></Field>
            <Field label="Channel fees (%)"><input className={input} type="number" min="0" max="99" step="0.01" value={form.fee_percent} onChange={set('fee_percent')} /></Field>
            <Field label="Fixed fee per sale"><input className={input} type="number" min="0" step="0.01" value={form.fixed_fee} onChange={set('fixed_fee')} /></Field>
            <Field label="Target margin (%)"><input className={input} type="number" min="0" max="99" step="0.01" value={form.target_margin} onChange={set('target_margin')} /></Field>
          </div>
          <p className="text-xs text-slate-500">With fees or margin set, the minimum is worked out from each variant's cost, and the higher of the two is used.</p>
          {account?.channel === 'amazon' && (
            <div className="space-y-3 rounded bg-slate-50 p-3">
              <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={form.repricer_enabled} onChange={set('repricer_enabled')} /> Reprice automatically on Amazon</label>
              {form.repricer_enabled && (
                <div className="grid gap-3 sm:grid-cols-3">
                  <Field label="Maximum price"><input className={input} type="number" min="0" step="0.01" value={form.maximum} onChange={set('maximum')} /></Field>
                  <Field label="Step (price change each time)"><input className={input} type="number" min="0.01" step="0.01" value={form.repricer_step} onChange={set('repricer_step')} /></Field>
                  <Field label="Ignore these sellers (IDs, comma separated)"><input className={input} value={form.ignore_sellers} onChange={set('ignore_sellers')} /></Field>
                  <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={form.ignore_amazon} onChange={set('ignore_amazon')} /> Ignore Amazon itself as a competitor</label>
                </div>
              )}
            </div>
          )}
          <ErrorText>{error}</ErrorText>
          <div className="flex gap-2">
            <button className={btn} disabled={save.isPending}>Save rule</button>
            <button type="button" className={btnGhost} onClick={() => { setForm(null); setError('') }}>Cancel</button>
          </div>
        </form>
      )}
      {!form && <ErrorText>{error}</ErrorText>}
      {rules.isSuccess && !rules.data.length && <p className="text-sm text-slate-500">No price rules yet.</p>}
      <ul className="space-y-2">
        {(rules.data ?? []).map((r) => (
          <li key={r.id} className="flex flex-wrap items-center justify-between gap-2 rounded border border-slate-200 bg-white p-3 text-sm">
            <div>
              <strong>{NAME[r.channel]}</strong> · {byId[r.channel_account]?.name || ''} {r.sku ? `· ${r.sku}` : '· all variants'}
              <p className="text-slate-600">
                {r.adjustment === 'none' ? 'Master price' : r.adjustment === 'percent' ? `Master price ${r.adjustment_value > 0 ? '+' : ''}${r.adjustment_value}%` : `Master price ${r.adjustment_value > 0 ? '+' : ''}${r.adjustment_value}`}
                {r.rounding !== 'none' ? ` · rounding ${r.rounding}` : ''}
                {r.effective_minimum ? ` · minimum ${r.effective_minimum}` : ''}{r.maximum ? ` · maximum ${r.maximum}` : ''}
              </p>
            </div>
            <div className="flex items-center gap-2">
              {r.repricer_enabled && <Badge tone="blue">Repricer on</Badge>}
              {canEdit && <button className={btnGhost} disabled={apply.isPending} onClick={() => apply.mutate(r)}>Apply to listings</button>}
              {canEdit && <button className={btnGhost} onClick={() => window.confirm('Delete this rule?') && remove.mutate(r.id)}>Delete</button>}
            </div>
          </li>
        ))}
      </ul>
    </div>
  )
}

function PriceImport({ onJob }) {
  const ref = useRef(null)
  const [error, setError] = useState('')
  const upload = useMutation({
    mutationFn: (file) => {
      const body = new FormData()
      body.append('file', file)
      return api.post('/prices/import/', body).then((r) => ({ id: r.data.job_id, title: 'Price file' }))
    },
    onSuccess: (j) => { setError(''); onJob(j) },
    onError: (e) => setError(errorMessage(e)),
  })
  return (
    <div className="space-y-2 rounded border border-slate-200 bg-white p-4">
      <h2 className="font-semibold">Upload costs and limits</h2>
      <p className="text-sm text-slate-600">A CSV with the columns <code>sku</code>, <code>cost</code>, <code>price</code>, <code>minimum</code>, <code>maximum</code> and optionally <code>channel</code> (a channel ID). Each row gets its own result.</p>
      <input ref={ref} aria-label="Price file" type="file" accept=".csv,text/csv" className="text-sm" onChange={(e) => e.target.files[0] && upload.mutate(e.target.files[0])} />
      <ErrorText>{error}</ErrorText>
    </div>
  )
}

function PriceLog() {
  const log = useQuery({ queryKey: ['price-changes'], queryFn: () => api.get('/price-changes/').then((r) => r.data.results), refetchInterval: 30000 })
  return (
    <div className="space-y-2">
      <h2 className="font-semibold">Price log</h2>
      {log.isSuccess && !log.data.length && <p className="text-sm text-slate-500">No price changes yet.</p>}
      {log.data?.length > 0 && (
        <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white shadow-sm"><table className="w-full min-w-[640px] text-left text-sm">
          <thead className="bg-slate-50 text-slate-600">
            <tr><th className="p-2">When</th><th className="p-2">SKU</th><th className="p-2">Channel</th><th className="p-2">Old</th><th className="p-2">New</th><th className="p-2">Why</th></tr>
          </thead>
          <tbody>
            {log.data.map((c) => (
              <tr key={c.id} className="border-t border-slate-100">
                <td className="p-2">{when(c.created_at)}</td><td className="p-2">{c.sku}</td><td className="p-2">{NAME[c.channel]}</td>
                <td className="p-2">{c.old_price ?? '—'}</td><td className="p-2 font-medium">{c.new_price}</td>
                <td className="p-2">{SOURCE[c.source]}{c.reason ? ` · ${c.reason}` : ''}{c.user_email ? ` · ${c.user_email}` : ''}</td>
              </tr>
            ))}
          </tbody>
        </table></div>
      )}
    </div>
  )
}
