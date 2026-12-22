import { useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { api, errorMessage } from '../../shared/api/client'
import { AuthCard, ErrorText } from '../../shared/components/ui'

export default function VerifyEmailPage() {
  const [sp] = useSearchParams()
  const token = sp.get('token')
  const [state, setState] = useState(token ? 'working' : 'error')
  const [error, setError] = useState(token ? '' : 'This link is incomplete.')
  const started = useRef(false)

  useEffect(() => {
    if (!token || started.current) return
    started.current = true
    api
      .post('/auth/verify-email/', { token })
      .then(() => setState('done'))
      .catch((e) => {
        setError(errorMessage(e))
        setState('error')
      })
  }, [token])

  return (
    <AuthCard title="Verify email">
      {state === 'working' && <p className="text-sm text-slate-600">Checking your link…</p>}
      {state === 'done' && <p className="text-sm text-green-700">Your email is verified.</p>}
      <ErrorText>{state === 'error' ? error : ''}</ErrorText>
      <Link className="text-sm underline" to="/login">Go to sign in</Link>
    </AuthCard>
  )
}
