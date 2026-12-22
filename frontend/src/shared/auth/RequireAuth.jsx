import { Navigate, useLocation } from 'react-router-dom'
import { useAuth } from './AuthContext'

export default function RequireAuth({ children }) {
  const { authed, loading, workspace } = useAuth()
  const loc = useLocation()
  if (!authed) {
    const next = encodeURIComponent(loc.pathname + loc.search)
    return <Navigate to={`/login?next=${next}`} replace />
  }
  if (loading) return <p className="p-6 text-slate-500">Loading…</p>
  if (!workspace) return <p className="p-6 text-slate-500">You do not belong to any workspace yet.</p>
  return children
}
