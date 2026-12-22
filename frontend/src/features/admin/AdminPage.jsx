import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { api, errorMessage } from '../../shared/api/client'
import { Badge, ErrorText, btn, btnGhost, input } from '../../shared/components/ui'
import { when } from '../../shared/format'

const TABS = [['customers', 'Customers'], ['failed-jobs', 'Failed jobs'], ['connections', 'Connection problems'], ['support-grants', 'Support access']]

// Platform staff only. The server refuses everyone else, so a customer who opens this sees an error, not data.
export default function AdminPage() {
  const [tab, setTab] = useState('customers')
  const [q, setQ] = useState('')
  const data = useQuery({ queryKey: ['admin', tab, q], queryFn: () => api.get(`/admin/${tab}/`, { params: tab === 'customers' && q ? { q } : {} }).then((r) => r.data) })
  const rows = Array.isArray(data.data) ? data.data : data.data?.results ?? []
  return (
    <section className="space-y-4">
      <h1 className="text-2xl font-semibold">Super admin</h1>
      <div className="flex gap-1">{TABS.map(([id, label]) => <button key={id} className={tab === id ? btn : btnGhost} onClick={() => setTab(id)}>{label}</button>)}</div>
      {tab === 'customers' && <input aria-label="Search customers" className={`${input} max-w-sm`} placeholder="Search by name or email" value={q} onChange={(e) => setQ(e.target.value)} />}
      <ErrorText>{data.isError ? (data.error.response?.status === 403 ? 'This area is for platform staff only.' : errorMessage(data.error)) : ''}</ErrorText>
      {data.isSuccess && !rows.length && <p className="text-sm text-slate-500">Nothing to show.</p>}
      <ul className="space-y-2 text-sm">
        {rows.map((r) => (
          <li key={`${tab}-${r.id ?? r.workspace_id}`} className="rounded border border-slate-200 bg-white p-3">
            {tab === 'customers' && (
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div><strong>{r.name}</strong> <span className="text-slate-500">#{r.id} · {r.owner}</span><p className="text-slate-600">{r.plan} · {r.channels} channel(s) · {r.members} member(s)</p></div>
                <div className="flex items-center gap-2">
                  {r.status && <Badge tone={r.status === 'ended' ? 'red' : r.status === 'past_due' ? 'amber' : 'green'}>{r.status}</Badge>}
                  {r.connection_problems > 0 && <Badge tone="amber">{r.connection_problems} connection problem(s)</Badge>}
                  {r.support_access && <Badge tone="blue">Support access on</Badge>}
                </div>
              </div>
            )}
            {tab === 'failed-jobs' && <div><strong>{r.type}</strong> · {r.channel} · {r.workspace} <span className="text-slate-500">· {r.attempts} attempts · {when(r.updated_at)}</span><p className="text-red-700">{r.error}</p></div>}
            {tab === 'connections' && <div><strong>{r.channel}</strong> {r.name} · {r.workspace} <Badge tone="amber">{r.status}</Badge><p className="text-slate-600">{r.error || 'No error recorded.'} Last sync: {when(r.last_sync)}</p></div>}
            {tab === 'support-grants' && <div><strong>{r.workspace}</strong> <span className="text-slate-500">#{r.workspace_id} · until {when(r.expires_at)}</span></div>}
          </li>
        ))}
      </ul>
    </section>
  )
}
