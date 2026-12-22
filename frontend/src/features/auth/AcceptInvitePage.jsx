import { useEffect, useRef, useState } from 'react'
import { Link, Navigate, useLocation, useSearchParams } from 'react-router-dom'
import { useQueryClient } from '@tanstack/react-query'
import { api, errorMessage } from '../../shared/api/client'
import { useAuth } from '../../shared/auth/AuthContext'
import { AuthCard, ErrorText } from '../../shared/components/ui'

export default function AcceptInvitePage() {
  const { authed, selectWorkspace } = useAuth()
  const [sp] = useSearchParams()
  const loc = useLocation()
  const qc = useQueryClient()
  const token = sp.get('token')
  const [state, setState] = useState('working')
  const [error, setError] = useState('')
  const started = useRef(false)

  useEffect(() => {
    if (!authed || !token || started.current) return
    started.current = true
    api
      .post('/workspaces/invites/accept/', { token })
      .then(async (r) => {
        await qc.invalidateQueries({ queryKey: ['workspaces'] })
        selectWorkspace(r.data.workspace)
        setState('done')
      })
      .catch((e) => {
        setError(errorMessage(e))
        setState('error')
      })
  }, [authed, token, qc, selectWorkspace])

  if (!authed) return <Navigate to={`/login?next=${encodeURIComponent(loc.pathname + loc.search)}`} replace />
  return (
    <AuthCard title="Workspace invite">
      {!token && <ErrorText>This link is incomplete.</ErrorText>}
      {token && state === 'working' && <p className="text-sm text-slate-600">Joining…</p>}
      {state === 'done' && <p className="text-sm text-green-700">You joined the workspace.</p>}
      <ErrorText>{state === 'error' ? error : ''}</ErrorText>
      <Link className="text-sm underline" to="/">Open the app</Link>
    </AuthCard>
  )
}
