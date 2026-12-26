import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, errorMessage } from '../../shared/api/client'
import { useAuth } from '../../shared/auth/AuthContext'
import { Badge, ErrorText, Field, btn, btnGhost, input } from '../../shared/components/ui'
import { money } from '../../shared/format'

const GROUPS = [['channel', 'By channel'], ['sku', 'By SKU'], ['date', 'By date']]
const iso = (d) => d.toISOString().slice(0, 10)
const daysAgo = (n) => iso(new Date(Date.now() - n * 86400000))

export default function ReportsPage() {
  const { workspace, canEdit } = useAuth()
  const [group, setGroup] = useState('channel')
  const [start, setStart] = useState(daysAgo(29))
  const [end, setEnd] = useState(daysAgo(0))
  const params = { start, end, group_by: group }
  const profit = useQuery({ queryKey: ['report-profit', workspace.id, params], queryFn: () => api.get('/reports/profit/', { params }).then((r) => r.data) })
  const products = useQuery({ queryKey: ['report-products', workspace.id, start, end], queryFn: () => api.get('/reports/products/', { params: { start, end } }).then((r) => r.data) })
  const cur = profit.data?.currency ?? workspace.currency ?? 'USD'
  const m = (v) => money(v, cur)
  return (
    <section className="space-y-6">
      <h1 className="text-2xl font-semibold">Reports</h1>
      <div className="flex flex-wrap items-end gap-3">
        <Field label="From"><input aria-label="From" className={input} type="date" value={start} onChange={(e) => setStart(e.target.value)} /></Field>
        <Field label="To"><input aria-label="To" className={input} type="date" value={end} onChange={(e) => setEnd(e.target.value)} /></Field>
        <div className="flex gap-1">
          {GROUPS.map(([id, label]) => <button key={id} className={group === id ? btn : btnGhost} onClick={() => setGroup(id)}>{label}</button>)}
        </div>
      </div>
      <ErrorText>{profit.isError ? errorMessage(profit.error) : ''}</ErrorText>
      {profit.data?.warnings.map((w) => <p key={w} role="note" className="rounded bg-amber-50 px-3 py-2 text-sm text-amber-900">{w}</p>)}
      {profit.isSuccess && (
        <div className="space-y-2">
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Stat label="Orders" value={profit.data.totals.orders} />
            <Stat label="Units" value={profit.data.totals.units} />
            <Stat label="Sales" value={m(profit.data.totals.revenue)} />
            <Stat label="Profit" value={m(profit.data.totals.profit)} tone={Number(profit.data.totals.profit) < 0 ? 'text-red-700' : 'text-green-700'}
              note={profit.data.totals.fees_estimated && <Badge tone="amber">Fees are estimated</Badge>} />
          </div>
          {!profit.data.rows.length ? <p className="text-sm text-slate-500">No orders in this period.</p> : (
            <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white shadow-sm"><table className="w-full min-w-[700px] text-left text-sm">
              <thead className="bg-slate-50 text-slate-600">
                <tr><th className="p-2 capitalize">{GROUPS.find(([id]) => id === group)[1].replace('By ', '')}</th><th className="p-2">Orders</th><th className="p-2">Units</th><th className="p-2">Sales</th><th className="p-2">Cost</th><th className="p-2">Fees</th><th className="p-2">Shipping</th><th className="p-2">Refunds</th><th className="p-2">Profit</th></tr>
              </thead>
              <tbody>
                {profit.data.rows.map((r) => (
                  <tr key={r.key} className="border-t border-slate-100">
                    <td className={`p-2 font-medium ${group === 'channel' ? 'capitalize' : ''}`}>{r.key}</td><td className="p-2">{r.orders}</td><td className="p-2">{r.units}</td>
                    <td className="p-2">{m(r.revenue)}</td><td className="p-2">{m(r.cost)}</td>
                    <td className="p-2">{m(r.fees)}{r.fees_estimated ? ' (est.)' : ''}</td><td className="p-2">{m(r.shipping)}</td><td className="p-2">{m(r.refunds)}</td>
                    <td className={`p-2 font-medium ${Number(r.profit) < 0 ? 'text-red-700' : ''}`}>{m(r.profit)}</td>
                  </tr>
                ))}
              </tbody>
            </table></div>
          )}
        </div>
      )}
      {products.isSuccess && (
        <div className="grid gap-4 md:grid-cols-3">
          <List title="Loss-making" items={products.data.loss_making} detail={(i) => `profit ${m(i.profit)}`} />
          <List title={`Slow-moving (no sales in ${products.data.slow_days} days)`} items={products.data.slow_moving} detail={(i) => `${i.on_hand} in stock`} />
          <List title="Out of stock" items={products.data.out_of_stock} detail={() => '0 available'} />
        </div>
      )}
      {canEdit && <Rates currency={workspace.currency ?? 'USD'} />}
    </section>
  )
}

function Stat({ label, value, tone = '', note }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <p className="text-sm text-slate-500">{label}</p>
      <p className={`mt-1 text-2xl font-semibold ${tone}`}>{value}</p>
      {note && <div className="mt-2">{note}</div>}
    </div>
  )
}

function List({ title, items, detail }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4 text-sm shadow-sm">
      <h2 className="mb-2 font-semibold">{title}</h2>
      {!items.length ? <p className="text-slate-500">None.</p> : (
        <ul className="max-h-60 space-y-1 overflow-y-auto">
          {items.map((i) => <li key={i.sku} className="flex items-start justify-between gap-3"><span className="min-w-0 break-words">{i.sku}{i.title ? ` · ${i.title}` : ''}</span><span className="shrink-0 whitespace-nowrap text-slate-500">{detail(i)}</span></li>)}
        </ul>
      )}
    </div>
  )
}

function Rates({ currency }) {
  const qc = useQueryClient()
  const [code, setCode] = useState('')
  const [rate, setRate] = useState('')
  const [error, setError] = useState('')
  const rates = useQuery({ queryKey: ['fx-rates'], queryFn: () => api.get('/fx-rates/').then((r) => r.data.results) })
  const save = useMutation({
    mutationFn: () => api.post('/fx-rates/', { currency: code, rate }),
    onSuccess: () => { setCode(''); setRate(''); setError(''); qc.invalidateQueries({ queryKey: ['fx-rates'] }); qc.invalidateQueries({ queryKey: ['report-profit'] }) },
    onError: (e) => setError(errorMessage(e)),
  })
  return (
    <div className="space-y-2 rounded border border-slate-200 bg-white p-4 text-sm">
      <h2 className="font-semibold">Exchange rates</h2>
      <p className="text-slate-600">Orders in other currencies are counted in {currency} using these rates. Orders in a currency with no rate are left out and listed above.</p>
      <ul>{(rates.data ?? []).map((r) => <li key={r.id}>1 {r.currency} = {r.rate} {currency}</li>)}</ul>
      <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); save.mutate() }}>
        <Field label="Currency"><input aria-label="Currency" className={`${input} !w-24`} maxLength={3} required value={code} onChange={(e) => setCode(e.target.value.toUpperCase())} /></Field>
        <Field label={`Rate to ${currency}`}><input aria-label="Rate" className={`${input} !w-32`} type="number" step="0.000001" min="0" required value={rate} onChange={(e) => setRate(e.target.value)} /></Field>
        <button className={btn} disabled={save.isPending}>Save rate</button>
      </form>
      <ErrorText>{error}</ErrorText>
    </div>
  )
}
