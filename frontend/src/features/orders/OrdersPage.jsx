import { useEffect, useState } from 'react'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, errorMessage } from '../../shared/api/client'
import { useAuth } from '../../shared/auth/AuthContext'
import { money, when } from '../../shared/format'
import { Badge, ErrorText, btn, btnGhost, input } from '../../shared/components/ui'

const TONE = { new: 'blue', accepted: 'blue', shipped: 'green', cancelled: 'grey', returned: 'amber', refunded: 'amber', oversold: 'red' }
const STATUSES = ['new', 'accepted', 'shipped', 'cancelled', 'returned', 'refunded', 'oversold']
const CHANNELS = ['woocommerce', 'shopify', 'ebay', 'amazon', 'bestbuy']

export default function OrdersPage() {
  const { workspace } = useAuth()
  const [page, setPage] = useState(1)
  const [status, setStatus] = useState('')
  const [channel, setChannel] = useState('')
  const [search, setSearch] = useState('')
  const [q, setQ] = useState('')
  const [open, setOpen] = useState(null)

  useEffect(() => {
    const t = setTimeout(() => setQ(search), 300)
    return () => clearTimeout(t)
  }, [search])
  useEffect(() => setPage(1), [status, channel, q])

  const orders = useQuery({
    queryKey: ['orders', workspace.id, page, status, channel, q],
    queryFn: () => api.get('/orders/', { params: { page, status, channel, q } }).then((r) => r.data),
    placeholderData: keepPreviousData,
  })
  const rows = orders.data?.results ?? []
  const pages = Math.max(1, Math.ceil((orders.data?.count ?? 0) / 50))

  return (
    <section className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <h1 className="mr-auto text-2xl font-semibold">Orders</h1>
        <input aria-label="Search orders" className={`${input} !w-48`} placeholder="Order number" value={search} onChange={(e) => setSearch(e.target.value)} />
        <select aria-label="Status filter" className={`${input} !w-36`} value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="">All statuses</option>
          {STATUSES.map((s) => <option key={s}>{s}</option>)}
        </select>
        <select aria-label="Channel filter" className={`${input} !w-36`} value={channel} onChange={(e) => setChannel(e.target.value)}>
          <option value="">All channels</option>
          {CHANNELS.map((c) => <option key={c}>{c}</option>)}
        </select>
      </div>
      <ErrorText>{orders.isError ? errorMessage(orders.error) : ''}</ErrorText>
      {orders.isSuccess && !rows.length && <p className="text-sm text-slate-500">No orders yet. They appear here once a connected channel receives a sale.</p>}

      <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white shadow-sm">
        <table className="w-full min-w-[640px] text-left text-sm">
          <thead className="bg-slate-50 text-xs uppercase text-slate-500">
            <tr><th className="p-2">Order</th><th>Channel</th><th>Status</th><th>Date</th><th>Items</th><th className="text-right">Total</th></tr>
          </thead>
          <tbody>
            {rows.map((o) => (
              <FragmentRow key={o.id} order={o} open={open === o.id} toggle={() => setOpen(open === o.id ? null : o.id)} />
            ))}
          </tbody>
        </table>
      </div>
      <div className="flex items-center justify-end gap-2 text-sm text-slate-600">
        <button className={btnGhost} disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>Previous</button>
        <span>Page {page} of {pages}</span>
        <button className={btnGhost} disabled={page >= pages} onClick={() => setPage((p) => p + 1)}>Next</button>
      </div>
    </section>
  )
}

function FragmentRow({ order: o, open, toggle }) {
  return (
    <>
      <tr className="cursor-pointer border-t border-slate-100 hover:bg-slate-50" onClick={toggle}>
        <td className="p-2 font-medium">{o.number || o.channel_order_id}</td>
        <td>{o.channel}</td>
        <td><Badge tone={TONE[o.status]}>{o.status}</Badge></td>
        <td>{when(o.ordered_at)}</td>
        <td>{o.lines.reduce((n, l) => n + l.quantity, 0)}</td>
        <td className="text-right">{money(o.total, o.currency)}</td>
      </tr>
      {open && (
        <tr className="bg-slate-50"><td colSpan={6} className="p-3"><OrderDetail order={o} /></td></tr>
      )}
    </>
  )
}

function OrderDetail({ order: o }) {
  const { canEdit } = useAuth()
  const qc = useQueryClient()
  const [carrier, setCarrier] = useState('')
  const [tracking, setTracking] = useState('')
  const [error, setError] = useState('')
  const add = useMutation({
    mutationFn: () => api.post(`/orders/${o.id}/tracking/`, { carrier, tracking }),
    onSuccess: () => { setCarrier(''); setTracking(''); setError(''); qc.invalidateQueries({ queryKey: ['orders'] }) },
    onError: (e) => setError(errorMessage(e)),
  })
  const closed = ['cancelled', 'refunded'].includes(o.status)
  return (
    <div className="space-y-3 text-sm">
      {o.status === 'oversold' && <ErrorText>This order was sold without enough stock. Check your stock and contact the buyer or cancel it on the channel.</ErrorText>}
      <ul>
        {o.lines.map((l) => (
          <li key={l.id}>{l.quantity} × {l.sku || <em>no SKU</em>} — {money(l.price, o.currency)} each</li>
        ))}
      </ul>
      {o.shipments.map((s) => (
        <p key={s.id}>Shipped with <strong>{s.carrier}</strong>, tracking {s.tracking} — {s.sent_at ? `sent to channel ${when(s.sent_at)}` : 'sending to channel…'}</p>
      ))}
      {canEdit && !closed && (
        <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); add.mutate() }}>
          <label className="block"><span className="mb-1 block font-medium">Carrier</span>
            <input aria-label="Carrier" className={`${input} !w-40`} required value={carrier} onChange={(e) => setCarrier(e.target.value)} /></label>
          <label className="block"><span className="mb-1 block font-medium">Tracking number</span>
            <input aria-label="Tracking number" className={`${input} !w-56`} required value={tracking} onChange={(e) => setTracking(e.target.value)} /></label>
          <button className={btn} disabled={add.isPending}>Send tracking</button>
        </form>
      )}
      <ErrorText>{error}</ErrorText>
    </div>
  )
}
