import { useState } from 'react'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { api, errorMessage } from '../../shared/api/client'
import { useAuth } from '../../shared/auth/AuthContext'
import { ErrorText, Field, btnGhost, input } from '../../shared/components/ui'
import { when } from '../../shared/format'

const KINDS = [['', 'Everything'], ['listing', 'Listings'], ['approval', 'Approvals'], ['price_rule', 'Price rules'], ['repricer', 'Repricer'],
  ['channel', 'Channels'], ['member', 'Team'], ['invite', 'Invites'], ['billing', 'Billing'], ['support', 'Support access'], ['ai', 'AI']]
const READERS = ['owner', 'admin', 'manager']

export default function ActivityPage() {
  const { workspace, role } = useAuth()
  const [f, setF] = useState({ user: '', action: '', start: '', end: '' })
  const [page, setPage] = useState(1)
  const set = (k) => (e) => { setF((s) => ({ ...s, [k]: e.target.value })); setPage(1) }
  const allowed = READERS.includes(role)
  const members = useQuery({ queryKey: ['members', workspace.id], enabled: allowed, queryFn: () => api.get(`/workspaces/${workspace.id}/members/`).then((r) => r.data) })
  const params = { page, ...Object.fromEntries(Object.entries(f).filter(([, v]) => v)) }
  const log = useQuery({ queryKey: ['activity', workspace.id, params], enabled: allowed, placeholderData: keepPreviousData, queryFn: () => api.get('/activity/', { params }).then((r) => r.data) })
  if (!allowed) return (
    <section className="space-y-2"><h1 className="text-2xl font-semibold">Activity</h1><p className="text-sm text-slate-500">Only an Owner, Admin or Manager can see the activity log.</p></section>
  )
  const rows = log.data?.results ?? []
  const pages = Math.max(1, Math.ceil((log.data?.count ?? 0) / 50))
  return (
    <section className="space-y-5">
      <div>
        <h1 className="text-2xl font-semibold">Activity</h1>
        <p className="text-sm text-slate-500">Everything your team and clients did in this workspace, newest first.</p>
      </div>
      <div className="flex flex-wrap items-end gap-3">
        <Field label="Person">
          <select aria-label="Person" className={input} value={f.user} onChange={set('user')}>
            <option value="">Everyone</option>
            {(members.data ?? []).map((m) => <option key={m.user_id} value={m.user_id}>{m.email}</option>)}
          </select>
        </Field>
        <Field label="What">
          <select aria-label="What" className={input} value={f.action} onChange={set('action')}>
            {KINDS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
        </Field>
        <Field label="From"><input aria-label="From" type="date" className={input} value={f.start} onChange={set('start')} /></Field>
        <Field label="To"><input aria-label="To" type="date" className={input} value={f.end} onChange={set('end')} /></Field>
      </div>
      <ErrorText>{log.isError ? errorMessage(log.error) : ''}</ErrorText>
      {log.isSuccess && !rows.length && <p className="text-sm text-slate-500">Nothing has happened that matches.</p>}
      {rows.length > 0 && (
        <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white shadow-sm">
          <table className="w-full min-w-[640px] text-left text-sm">
            <thead className="bg-slate-50 text-xs uppercase text-slate-500"><tr><th>When</th><th>Who</th><th>What</th><th>Details</th></tr></thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id} className="border-t border-slate-100">
                  <td className="whitespace-nowrap">{when(r.created_at)}</td>
                  <td>{r.user_email}</td>
                  <td className="font-medium">{r.summary}</td>
                  <td className="text-slate-600">{[r.target_type && `${r.target_type} ${r.target_id}`.trim(), r.changed.length ? `changed ${r.changed.join(', ')}` : ''].filter(Boolean).join(' · ') || '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <div className="flex items-center justify-end gap-2 text-sm text-slate-600">
        <button className={btnGhost} disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>Previous</button>
        <span>Page {page} of {pages}</span>
        <button className={btnGhost} disabled={page >= pages} onClick={() => setPage((p) => p + 1)}>Next</button>
      </div>
    </section>
  )
}
