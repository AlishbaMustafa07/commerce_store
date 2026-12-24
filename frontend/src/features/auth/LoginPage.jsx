import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { useMutation } from '@tanstack/react-query'
import { Link, Navigate, useNavigate, useSearchParams } from 'react-router-dom'
import { api, errorMessage } from '../../shared/api/client'
import { useAuth } from '../../shared/auth/AuthContext'
import { AuthCard, ErrorText, Field, btn, input } from '../../shared/components/ui'
import GoogleButton from './GoogleButton'

// Only allow redirects to pages inside this app.
export function safeNext(next) {
  return next && next.startsWith('/') && !next.startsWith('//') ? next : '/'
}

export default function LoginPage() {
  const { authed, login } = useAuth()
  const nav = useNavigate()
  const [sp] = useSearchParams()
  const next = safeNext(sp.get('next'))
  const { register, handleSubmit } = useForm()
  const [needOtp, setNeedOtp] = useState(false)
  const [error, setError] = useState('')
  const [googleToken, setGoogleToken] = useState('')

  const m = useMutation({
    mutationFn: (v) => {
      const token = v.idToken || googleToken // a Google sign-in carries its token; a later two-step code reuses it
      return (token ? api.post('/auth/google/', { id_token: token, otp: v.otp }) : api.post('/auth/login/', v)).then((r) => r.data)
    },
    onSuccess: (d) => {
      if (d.two_factor_required) {
        setNeedOtp(true)
        setError('')
        return
      }
      login(d)
      nav(next, { replace: true })
    },
    onError: (e) => setError(errorMessage(e)),
  })

  if (authed) return <Navigate to={next} replace />

  return (
    <AuthCard title="Sign in">
      <GoogleButton onToken={(t) => { setGoogleToken(t); m.mutate({ idToken: t, otp: '' }) }} />
      <form className="space-y-3" onSubmit={handleSubmit((v) => m.mutate(v))}>
        {!googleToken && (
          <>
            <Field label="Email">
              <input className={input} type="email" autoComplete="username" required {...register('email')} />
            </Field>
            <Field label="Password">
              <input className={input} type="password" autoComplete="current-password" required {...register('password')} />
            </Field>
          </>
        )}
        {needOtp && (
          <Field label="Two-step code">
            <input className={input} inputMode="numeric" autoComplete="one-time-code" autoFocus required {...register('otp')} />
          </Field>
        )}
        <ErrorText>{error}</ErrorText>
        <button className={`${btn} w-full`} disabled={m.isPending}>
          {needOtp ? 'Verify and sign in' : 'Sign in'}
        </button>
      </form>
      <div className="flex justify-between text-sm text-slate-600">
        <Link className="underline" to="/reset-password">Forgot password?</Link>
        <Link className="underline" to="/register">Create account</Link>
      </div>
    </AuthCard>
  )
}
