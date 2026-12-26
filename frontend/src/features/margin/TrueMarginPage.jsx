import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, errorMessage } from '../../shared/api/client'
import { useAuth } from '../../shared/auth/AuthContext'
import { money, when } from '../../shared/format'
import { ErrorText, btn, btnGhost, input } from '../../shared/components/ui'
import LockCard from './LockCard'

const DAYS = 30
const iso = (d) => d.toISOString().slice(0, 10)
const range = () => ({ start: iso(new Date(Date.now() - (DAYS - 1) * 86400000)), end: iso(new Date()) })
const NAMES = { amazon: 'Amazon', ebay: 'eBay', bestbuy: 'Best Buy', shopify: 'Shopify', woocommerce: 'WooCommerce' }
const margin = (r) => (Number(r.revenue) ? `${((Number(r.profit) / Number(r.revenue)) * 100).toFixed(1)}%` : '—')

function useProfit(groupBy) {
  const { workspace } = useAuth()
  const params = { ...range(), group_by: groupBy }
  return useQuery({ queryKey: ['report-profit', workspace.id, params], queryFn: () => api.get('/reports/profit/', { params }).then((r) => r.data) })
}

function useProducts() {
  const { workspace } = useAuth()
  const params = range()
  return useQuery({ queryKey: ['report-products', workspace.id, params], queryFn: () => api.get('/reports/products/', { params }).then((r) => r.data) })
}

function Loading({ query, children }) {
  if (query.isError) return <ErrorText>{errorMessage(query.error)}</ErrorText>
  if (!query.data) return <p className="text-sm text-slate-500">Loading…</p>
  return children(query.data)
}

function Tile({ label, value, tone = '' }) {
  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
      <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">{label}</p>
      <p className={`mt-2 text-2xl font-semibold ${tone}`}>{value}</p>
    </div>
  )
}

function Table({ head, rows, empty = 'Nothing to show for this period.' }) {
  if (!rows.length) return <p className="rounded-2xl border border-slate-200 bg-white p-5 text-sm text-slate-500">{empty}</p>
  return (
    <div className="overflow-x-auto rounded-2xl border border-slate-200 bg-white shadow-sm">
      <table className="w-full min-w-[640px] text-left text-sm">
        <thead className="bg-slate-50 text-slate-600">
          <tr>{head.map((h) => <th key={h}>{h}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map(([key, ...cells]) => (
            <tr key={key} className="border-t border-slate-100">{cells.map((c, i) => <td key={head[i]}>{c}</td>)}</tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

const Profit = ({ value, cur }) => <span className={`font-semibold ${Number(value) < 0 ? 'text-red-700' : 'text-green-700'}`}>{money(value, cur)}</span>

function ProfitTable({ data, first, label = (k) => k }) {
  const cur = data.currency
  return (
    <Table
      head={[first, 'Orders', 'Units', 'Sales', 'Cost', 'Fees', 'Shipping', 'Refunds', 'Profit', 'Margin']}
      rows={data.rows.map((r) => [r.key, label(r.key), r.orders, r.units, money(r.revenue, cur), money(r.cost, cur), money(r.fees, cur),
        money(r.shipping, cur), money(r.refunds, cur), <Profit value={r.profit} cur={cur} />, margin(r)])}
    />
  )
}

function Overview() {
  const byChannel = useProfit('channel')
  const byDate = useProfit('date')
  return (
    <Loading query={byChannel}>
      {(d) => {
        const t = d.totals
        const max = Math.max(1, ...(byDate.data?.rows ?? []).map((r) => Number(r.profit)))
        return (
          <>
            <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
              <Tile label="Sales" value={money(t.revenue, d.currency)} />
              <Tile label="Net profit" value={money(t.profit, d.currency)} tone={Number(t.profit) < 0 ? 'text-red-700' : 'text-green-700'} />
              <Tile label="Margin" value={margin(t)} />
              <Tile label="Orders" value={t.orders} />
            </div>
            <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
              <h2 className="mb-4 font-semibold">Profit per day</h2>
              <div className="flex h-40 items-end gap-1">
                {(byDate.data?.rows ?? []).map((r) => (
                  <div key={r.key} title={`${r.key}: ${money(r.profit, d.currency)}`} className="flex-1 rounded-t bg-orange-400" style={{ height: `${Math.max(2, (Number(r.profit) / max) * 100)}%` }} />
                ))}
              </div>
            </div>
            <ProfitTable data={d} first="Channel" label={(k) => NAMES[k] ?? k} />
          </>
        )
      }}
    </Loading>
  )
}

function CrossChannel() {
  return (
    <Loading query={useProfit('channel')}>
      {(d) => {
        const max = Math.max(1, ...d.rows.map((r) => Number(r.profit)))
        return (
          <>
            <div className="space-y-3 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
              {[...d.rows].sort((a, b) => b.profit - a.profit).map((r) => (
                <div key={r.key}>
                  <div className="mb-1 flex justify-between text-sm">
                    <span className="font-medium">{NAMES[r.key] ?? r.key}</span>
                    <span>{money(r.profit, d.currency)} · {margin(r)} margin</span>
                  </div>
                  <div className="h-2.5 rounded-full bg-slate-100">
                    <div className="h-2.5 rounded-full bg-orange-500" style={{ width: `${Math.max(0, (Number(r.profit) / max) * 100)}%` }} />
                  </div>
                </div>
              ))}
              {!d.rows.length && <p className="text-sm text-slate-500">No orders in this period.</p>}
            </div>
            <ProfitTable data={d} first="Channel" label={(k) => NAMES[k] ?? k} />
          </>
        )
      }}
    </Loading>
  )
}

function SkuPnl() {
  return <Loading query={useProfit('sku')}>{(d) => <ProfitTable data={d} first="SKU" />}</Loading>
}

function Orders() {
  return (
    <Loading query={useProfit('order')}>
      {(d) => (
        <Table
          head={['Date', 'Channel', 'Order', 'Sales', 'Cost', 'Fees', 'Shipping', 'Profit']}
          rows={[...d.rows].reverse().map((r) => {
            const [date, channel, number] = r.key.split(' · ')
            return [r.key, date, NAMES[channel] ?? channel, number, money(r.revenue, d.currency), money(r.cost, d.currency),
              money(r.fees, d.currency), money(r.shipping, d.currency), <Profit value={r.profit} cur={d.currency} />]
          })}
        />
      )}
    </Loading>
  )
}

function Payouts() {
  return (
    <>
      <p role="note" className="rounded-lg bg-amber-50 px-4 py-2.5 text-sm text-amber-900">
        These are estimates worked out from your orders (sales minus channel fees and refunds). Actual bank payouts are not imported from the channels yet.
      </p>
      <Loading query={useProfit('channel')}>
        {(d) => (
          <Table
            head={['Channel', 'Sales', 'Fees', 'Refunds', 'Estimated payout']}
            rows={d.rows.map((r) => [r.key, NAMES[r.key] ?? r.key, money(r.revenue, d.currency), money(r.fees, d.currency), money(r.refunds, d.currency),
              <b>{money(r.revenue - r.fees - r.refunds, d.currency)}</b>])}
          />
        )}
      </Loading>
    </>
  )
}

function CostRow({ variant: v, canEdit }) {
  const qc = useQueryClient()
  const [cost, setCost] = useState(v.cost ?? '')
  const save = useMutation({
    mutationFn: () => api.patch(`/variants/${v.id}/`, { cost: cost === '' ? null : cost }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['variants'] }); qc.invalidateQueries({ queryKey: ['report-profit'] }) },
  })
  return (
    <tr className="border-t border-slate-100">
      <td className="font-medium">{v.sku}</td>
      <td>{v.price == null ? '—' : money(v.price)}</td>
      <td><input aria-label={`Cost of ${v.sku}`} className={`${input} !w-32`} type="number" min="0" step="0.01" disabled={!canEdit} value={cost} onChange={(e) => setCost(e.target.value)} /></td>
      <td>
        {canEdit && <button className={btnGhost} disabled={save.isPending || String(cost) === String(v.cost ?? '')} onClick={() => save.mutate()}>Save</button>}
        {save.isError && <span className="ml-2 text-red-700">{errorMessage(save.error)}</span>}
      </td>
    </tr>
  )
}

function Costs() {
  const { workspace, canEdit } = useAuth()
  const [page, setPage] = useState(1)
  const variants = useQuery({ queryKey: ['variants', workspace.id, page], queryFn: () => api.get('/variants/', { params: { page } }).then((r) => r.data) })
  return (
    <Loading query={variants}>
      {(d) => (
        <>
          <p className="text-sm text-slate-500">The product cost you enter here is used for every profit figure.</p>
          <div className="overflow-x-auto rounded-2xl border border-slate-200 bg-white shadow-sm">
            <table className="w-full text-left text-sm">
              <thead className="bg-slate-50 text-slate-600"><tr><th>SKU</th><th>Price</th><th>Cost</th><th /></tr></thead>
              <tbody>{d.results.map((v) => <CostRow key={v.id} variant={v} canEdit={canEdit} />)}</tbody>
            </table>
          </div>
          {(d.previous || d.next) && (
            <div className="flex gap-2">
              <button className={btnGhost} disabled={!d.previous} onClick={() => setPage(page - 1)}>Previous</button>
              <button className={btnGhost} disabled={!d.next} onClick={() => setPage(page + 1)}>Next</button>
            </div>
          )}
        </>
      )}
    </Loading>
  )
}

function Recovery() {
  const bySku = useProfit('sku')
  const products = useProducts()
  return (
    <>
      <p role="note" className="rounded-lg bg-amber-50 px-4 py-2.5 text-sm text-amber-900">
        This shows where money is being lost. Automatic reimbursement claims with the marketplaces are not available yet.
      </p>
      <Loading query={bySku}>
        {(d) => (
          <>
            <h2 className="font-semibold">Money lost to refunds</h2>
            <Table
              head={['SKU', 'Sales', 'Refunds']}
              empty="No refunds in this period."
              rows={d.rows.filter((r) => Number(r.refunds) > 0).map((r) => [r.key, r.key, money(r.revenue, d.currency), money(r.refunds, d.currency)])}
            />
          </>
        )}
      </Loading>
      <Loading query={products}>
        {(d) => (
          <>
            <h2 className="font-semibold">Loss-making products</h2>
            <Table head={['SKU', 'Sales', 'Loss']} empty="No product lost money in this period." rows={d.loss_making.map((r) => [r.sku, r.sku, money(r.revenue), money(r.profit)])} />
          </>
        )}
      </Loading>
    </>
  )
}

function Alerts() {
  const { workspace } = useAuth()
  const qc = useQueryClient()
  const alerts = useQuery({ queryKey: ['notifications', workspace.id], queryFn: () => api.get('/notifications/').then((r) => r.data.results) })
  const readAll = useMutation({ mutationFn: () => api.post('/notifications/read-all/'), onSuccess: () => qc.invalidateQueries({ queryKey: ['notifications'] }) })
  return (
    <Loading query={alerts}>
      {(list) => (
        <>
          {list.some((n) => !n.read) && <button className={btn} onClick={() => readAll.mutate()}>Mark all as read</button>}
          <ul className="divide-y divide-slate-100 rounded-2xl border border-slate-200 bg-white text-sm shadow-sm">
            {list.map((n) => (
              <li key={n.id} className="flex items-start gap-3 p-4">
                <span className={`mt-1.5 h-2 w-2 shrink-0 rounded-full ${n.read ? 'bg-slate-300' : 'bg-orange-500'}`} />
                <span className="flex-1">{n.message}</span>
                <span className="whitespace-nowrap text-slate-500">{when(n.updated_at)}</span>
              </li>
            ))}
            {!list.length && <li className="p-4 text-slate-500">No alerts.</li>}
          </ul>
          <p className="text-sm text-slate-500">Stock levels are on <Link className="underline" to="/stock">Inventory Sync</Link>.</p>
        </>
      )}
    </Loading>
  )
}

const TABS = {
  overview: ['Overview', Overview],
  'cross-channel': ['Cross-Channel', CrossChannel],
  sku: ['SKU P&L', SkuPnl],
  orders: ['Orders', Orders],
  payouts: ['Payouts', Payouts],
  costs: ['Costs', Costs],
  recovery: ['Recovery', Recovery],
  alerts: ['Alerts', Alerts],
}

export default function TrueMarginPage() {
  const { tab = 'overview' } = useParams()
  const { workspace } = useAuth()
  const billing = useQuery({ queryKey: ['billing', workspace.id], queryFn: () => api.get('/billing/').then((r) => r.data) })
  const [title, Tab] = TABS[tab] ?? TABS.overview

  if (billing.isLoading) return <p className="text-sm text-slate-500">Loading…</p>
  if (billing.data?.subscription?.status === 'ended') return <LockCard feature="True Margin" />

  return (
    <section className="space-y-5">
      <div>
        <p className="text-xs font-semibold uppercase tracking-widest text-orange-600">True Margin</p>
        <h1 className="text-2xl font-semibold">{title}</h1>
        {!['costs', 'alerts'].includes(tab) && <p className="text-sm text-slate-500">Last {DAYS} days</p>}
      </div>
      <Tab />
    </section>
  )
}
