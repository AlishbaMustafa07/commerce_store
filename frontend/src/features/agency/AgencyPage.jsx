import { useQuery } from '@tanstack/react-query'
import { api, errorMessage } from '../../shared/api/client'
import { useAuth } from '../../shared/auth/AuthContext'
import { Badge, ErrorText, btnGhost } from '../../shared/components/ui'

const TONE = { critical: 'red', attention: 'amber', setup: 'blue', healthy: 'green' }
const LABEL = { critical: 'Critical', attention: 'Attention', setup: 'Setup', healthy: 'Healthy' }

export default function AgencyPage() {
  const { selectWorkspace } = useAuth()
  const board = useQuery({ queryKey: ['agency-clients'], queryFn: () => api.get('/agency/clients/').then((r) => r.data), refetchInterval: 60000 })
  const d = board.data
  return (
    <section className="space-y-4">
      <h1 className="text-2xl font-semibold">Agency board</h1>
      <ErrorText>{board.isError ? errorMessage(board.error) : ''}</ErrorText>
      {d && (
        <>
          <div className="flex gap-3 text-sm">
            {Object.keys(LABEL).map((k) => <span key={k} className="flex items-center gap-1"><Badge tone={TONE[k]}>{LABEL[k]}</Badge> {d.summary[k]}</span>)}
          </div>
          <ul className="space-y-2">
            {d.clients.map((c) => (
              <li key={c.id} className="flex flex-wrap items-center justify-between gap-2 rounded border border-slate-200 bg-white p-3 text-sm">
                <div>
                  <div className="flex items-center gap-2"><strong>{c.name}</strong><Badge tone={TONE[c.level]}>{LABEL[c.level]}</Badge></div>
                  {c.reasons.length > 0 && <ul className="list-disc pl-5 text-slate-600">{c.reasons.map((r) => <li key={r}>{r}</li>)}</ul>}
                  <p className="text-slate-500">{c.channels} channel(s){c.pending_approvals ? ` · ${c.pending_approvals} approval(s) waiting` : ''}</p>
                </div>
                <button className={btnGhost} onClick={() => selectWorkspace(c.id)}>Open</button>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  )
}
