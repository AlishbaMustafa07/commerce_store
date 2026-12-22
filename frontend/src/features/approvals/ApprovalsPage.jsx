import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, errorMessage } from '../../shared/api/client'
import { useAuth } from '../../shared/auth/AuthContext'
import { Badge, ErrorText, btn, btnDanger, btnGhost, input } from '../../shared/components/ui'
import { when } from '../../shared/format'

const TONE = { pending: 'blue', approved: 'green', rejected: 'red' }
const APPROVERS = ['owner', 'admin', 'client_approver']
const FIELDS = [['title', 'Title'], ['description', 'Description'], ['bullets', 'Bullet points'], ['brand', 'Brand']]
const show = (v) => (Array.isArray(v) ? v.join('\n') : v ?? '')

export default function ApprovalsPage() {
  const { workspace, role } = useAuth()
  const [status, setStatus] = useState('pending')
  const list = useQuery({ queryKey: ['approvals', workspace.id, status], queryFn: () => api.get('/approvals/', { params: status ? { status } : {} }).then((r) => r.data.results) })
  return (
    <section className="space-y-4">
      <h1 className="text-2xl font-semibold">Approvals</h1>
      <div className="flex gap-1">
        {[['pending', 'Waiting'], ['approved', 'Approved'], ['rejected', 'Rejected'], ['', 'All']].map(([id, label]) => (
          <button key={id} className={status === id ? btn : btnGhost} onClick={() => setStatus(id)}>{label}</button>
        ))}
      </div>
      {list.isSuccess && !list.data.length && <p className="text-sm text-slate-500">Nothing here.</p>}
      <div className="space-y-4">{(list.data ?? []).map((a) => <Card key={a.id} a={a} canDecide={APPROVERS.includes(role)} />)}</div>
    </section>
  )
}

function Card({ a, canDecide }) {
  const qc = useQueryClient()
  const [comment, setComment] = useState('')
  const [error, setError] = useState('')
  const decide = useMutation({
    mutationFn: (verb) => api.post(`/approvals/${a.id}/${verb}/`, { comment }),
    onSuccess: () => { setError(''); qc.invalidateQueries({ queryKey: ['approvals'] }); qc.invalidateQueries({ queryKey: ['listings'] }) },
    onError: (e) => setError(errorMessage(e)),
  })
  const rows = FIELDS.filter(([k]) => k in a.proposed)
  return (
    <div className="space-y-3 rounded border border-slate-200 bg-white p-4 text-sm">
      <div className="flex items-start justify-between gap-2">
        <div>
          <h2 className="font-semibold">{a.title}</h2>
          <p className="text-slate-500">Proposed by {a.requested_by_email ?? 'someone'} · {when(a.requested_at)}{a.note ? ` · “${a.note}”` : ''}</p>
        </div>
        <Badge tone={TONE[a.status]}>{a.status}</Badge>
      </div>
      <div className="grid grid-cols-[7rem_1fr_1fr] gap-2">
        <span /><strong>Live now</strong><strong>Proposed</strong>
        {rows.map(([k, label]) => (
          <div key={k} className="contents">
            <span className="text-slate-500">{label}</span>
            <p className="whitespace-pre-wrap text-slate-600">{show(a.live[k]) || '—'}</p>
            <p className="whitespace-pre-wrap bg-green-50">{show(a.proposed[k]) || '—'}</p>
          </div>
        ))}
      </div>
      {a.status !== 'pending' && <p className="text-slate-600">Decided by {a.decided_by_email} · {when(a.decided_at)}{a.comment ? ` · “${a.comment}”` : ''}</p>}
      {a.status === 'pending' && canDecide && (
        <div className="space-y-2">
          <input aria-label="Comment" className={input} placeholder="Comment (needed to reject)" value={comment} onChange={(e) => setComment(e.target.value)} />
          <ErrorText>{error}</ErrorText>
          <div className="flex gap-2">
            <button className={btn} disabled={decide.isPending} onClick={() => decide.mutate('approve')}>Approve</button>
            <button className={btnDanger} disabled={decide.isPending} onClick={() => decide.mutate('reject')}>Reject</button>
          </div>
        </div>
      )}
    </div>
  )
}
