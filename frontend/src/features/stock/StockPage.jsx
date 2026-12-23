import { useEffect, useState } from 'react'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, errorMessage } from '../../shared/api/client'
import { useAuth } from '../../shared/auth/AuthContext'
import { when } from '../../shared/format'
import { ErrorText, btnGhost, input } from '../../shared/components/ui'

export default function StockPage() {
  const { workspace } = useAuth()
  const [tab, setTab] = useState('counts')
  return (
    <section className="space-y-3">
      <h1 className="text-2xl font-semibold">Stock</h1>
      <div className="flex gap-1 border-b border-slate-200">
        {[['counts', 'Counts'], ['history', 'History']].map(([id, label]) => (
          <button key={id} onClick={() => setTab(id)} className={`px-3 py-2 text-sm ${tab === id ? 'border-b-2 border-slate-900 font-medium' : 'text-slate-500'}`}>{label}</button>
        ))}
      </div>
      {tab === 'counts' ? <Counts wsId={workspace.id} /> : <History wsId={workspace.id} />}
    </section>
  )
}

function Counts({ wsId }) {
  const { canEdit } = useAuth()
  const qc = useQueryClient()
  const [page, setPage] = useState(1)
  const [search, setSearch] = useState('')
  const [q, setQ] = useState('')
  const [error, setError] = useState('')
  useEffect(() => {
    const t = setTimeout(() => { setQ(search); setPage(1) }, 300)
    return () => clearTimeout(t)
  }, [search])

  const stock = useQuery({
    queryKey: ['stock', wsId, page, q],
    queryFn: () => api.get('/stock/', { params: { page, search: q } }).then((r) => r.data),
    placeholderData: keepPreviousData,
  })
  const adjust = useMutation({
    mutationFn: (v) => api.post('/stock/adjust/', v),
    onSuccess: () => { setError(''); qc.invalidateQueries({ queryKey: ['stock'] }) },
    onError: (e) => setError(errorMessage(e)),
  })
  const rows = stock.data?.results ?? []
  const pages = Math.max(1, Math.ceil((stock.data?.count ?? 0) / 50))
  return (
    <div className="space-y-3">
      <input aria-label="Search stock" className={`${input} !w-64`} placeholder="Search SKU or title" value={search} onChange={(e) => setSearch(e.target.value)} />
      <ErrorText>{error}</ErrorText>
      {stock.isSuccess && !rows.length && <p className="text-sm text-slate-500">No stock counts yet. They are created when you import products from a channel or adjust a count here.</p>}
      <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white shadow-sm">
        <table className="w-full min-w-[560px] text-left text-sm">
          <thead className="bg-slate-50 text-xs uppercase text-slate-500">
            <tr><th className="p-2">SKU</th><th>Product</th><th>On hand</th><th>Available</th>{canEdit && <th>Change by</th>}</tr>
          </thead>
          <tbody>
            {rows.map((r) => <Row key={r.variant_id} row={r} canEdit={canEdit} onAdjust={(change) => adjust.mutate({ variant: r.variant_id, change })} />)}
          </tbody>
        </table>
      </div>
      <div className="flex items-center justify-end gap-2 text-sm text-slate-600">
        <button className={btnGhost} disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>Previous</button>
        <span>Page {page} of {pages}</span>
        <button className={btnGhost} disabled={page >= pages} onClick={() => setPage((p) => p + 1)}>Next</button>
      </div>
    </div>
  )
}

function Row({ row: r, canEdit, onAdjust }) {
  const [change, setChange] = useState('')
  const n = Number(change)
  return (
    <tr className="border-t border-slate-100">
      <td className="p-2 font-medium">{r.sku}</td>
      <td>{r.title}</td>
      <td>{r.on_hand}</td>
      <td className={r.available === 0 ? 'font-semibold text-red-700' : ''}>{r.available}</td>
      {canEdit && (
        <td>
          <form className="flex items-center gap-2" onSubmit={(e) => { e.preventDefault(); onAdjust(n); setChange('') }}>
            <input aria-label={`Change ${r.sku}`} className={`${input} !w-24 min-w-24`} type="number" placeholder="+5 / -2" value={change} onChange={(e) => setChange(e.target.value)} />
            <button className={btnGhost} disabled={!n}>Apply</button>
          </form>
        </td>
      )}
    </tr>
  )
}

function History({ wsId }) {
  const [page, setPage] = useState(1)
  const moves = useQuery({
    queryKey: ['stock-history', wsId, page],
    queryFn: () => api.get('/stock/movements/', { params: { page } }).then((r) => r.data),
    placeholderData: keepPreviousData,
  })
  const rows = moves.data?.results ?? []
  const pages = Math.max(1, Math.ceil((moves.data?.count ?? 0) / 50))
  return (
    <div className="space-y-3">
      <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white shadow-sm">
        <table className="w-full min-w-[560px] text-left text-sm">
          <thead className="bg-slate-50 text-xs uppercase text-slate-500"><tr><th className="p-2">Time</th><th>SKU</th><th>Change</th><th>Reason</th><th>Source</th><th>User</th></tr></thead>
          <tbody>
            {rows.map((m) => (
              <tr key={m.id} className="border-t border-slate-100">
                <td className="p-2">{when(m.created_at)}</td><td>{m.sku}</td>
                <td className={m.change < 0 ? 'text-red-700' : 'text-green-700'}>{m.change > 0 ? `+${m.change}` : m.change}</td>
                <td>{m.reason}</td><td>{m.source}</td><td>{m.user_email ?? ''}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {moves.isSuccess && !rows.length && <p className="text-sm text-slate-500">No stock changes yet.</p>}
      <div className="flex items-center justify-end gap-2 text-sm text-slate-600">
        <button className={btnGhost} disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>Previous</button>
        <span>Page {page} of {pages}</span>
        <button className={btnGhost} disabled={page >= pages} onClick={() => setPage((p) => p + 1)}>Next</button>
      </div>
    </div>
  )
}
