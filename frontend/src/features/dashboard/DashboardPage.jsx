import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { api } from '../../shared/api/client'
import { useAuth } from '../../shared/auth/AuthContext'
import { when } from '../../shared/format'
import { Badge, btnGhost } from '../../shared/components/ui'

const STATUS = { connected: ['green', 'Connected'], needs_attention: ['amber', 'Needs attention'], disconnected: ['grey', 'Disconnected'] }

export default function DashboardPage() {
  const { workspace } = useAuth()
  const qc = useQueryClient()
  const alerts = useQuery({
    queryKey: ['notifications', workspace.id],
    queryFn: () => api.get('/notifications/').then((r) => r.data.results),
    refetchInterval: 30000,
  })
  const channels = useQuery({
    queryKey: ['channels', workspace.id],
    queryFn: () => api.get('/channels/').then((r) => r.data.results),
  })
  const readAll = useMutation({
    mutationFn: () => api.post('/notifications/read-all/'),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['notifications'] }),
  })
  const unread = (alerts.data ?? []).filter((a) => !a.read)

  return (
    <section className="space-y-6">
      <h1 className="text-2xl font-semibold">Dashboard</h1>

      <div className="space-y-2">
        <div className="flex items-center gap-3">
          <h2 className="font-semibold">Alerts {unread.length > 0 && <Badge tone="red">{unread.length}</Badge>}</h2>
          {unread.length > 0 && <button className={btnGhost} onClick={() => readAll.mutate()}>Mark all as read</button>}
        </div>
        {alerts.isSuccess && !unread.length && <p className="text-sm text-slate-500">Nothing needs your attention.</p>}
        <ul className="space-y-2">
          {unread.map((a) => (
            <li key={a.id} className="rounded border border-amber-200 bg-amber-50 p-3 text-sm">
              {a.message}
              <span className="ml-2 text-xs text-slate-500">
                {a.count > 1 ? `happened ${a.count} times · ` : ''}latest {when(a.updated_at)}
              </span>
            </li>
          ))}
        </ul>
      </div>

      <div className="space-y-2">
        <h2 className="font-semibold">Connections</h2>
        {channels.isSuccess && !channels.data.length && (
          <p className="text-sm text-slate-500">No channels yet. <Link className="underline" to="/channels">Connect your first channel</Link>.</p>
        )}
        <ul className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
          {(channels.data ?? []).map((c) => (
            <li key={c.id} className="flex items-center justify-between rounded border border-slate-200 bg-white p-3 text-sm">
              <span>{c.name || c.external_key}<br /><span className="text-xs text-slate-500">last sync {when(c.last_sync)}</span></span>
              <Badge tone={STATUS[c.status][0]}>{STATUS[c.status][1]}</Badge>
            </li>
          ))}
        </ul>
      </div>
    </section>
  )
}
