import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { useMutation } from '@tanstack/react-query'
import { Link, useNavigate } from 'react-router-dom'
import { api, errorMessage } from '../../shared/api/client'
import { useAuth } from '../../shared/auth/AuthContext'
import { AuthCard, ErrorText, Field, btn, input } from '../../shared/components/ui'
import GoogleButton from './GoogleButton'

export default function RegisterPage() {
  const { register, handleSubmit } = useForm()
  const [error, setError] = useState('')
  const { login } = useAuth()
  const nav = useNavigate()
  const google = useMutation({
    mutationFn: (token) => api.post('/auth/google/', { id_token: token }).then((r) => r.data),
    onSuccess: (d) => {
      if (d.two_factor_required) { setError('This account uses a two-step code. Please sign in on the sign-in page.'); return }
      login(d)
      nav('/', { replace: true })
    },
    onError: (e) => setError(errorMessage(e)),
  })
  const m = useMutation({
    mutationFn: (v) => api.post('/auth/register/', v),
    onError: (e) => setError(errorMessage(e)),
  })

  if (m.isSuccess) {
    return (
      <AuthCard title="Check your email">
        <p className="text-sm text-slate-600">We sent a link to confirm your address. Open it, then sign in.</p>
        <Link className="text-sm underline" to="/login">Go to sign in</Link>
      </AuthCard>
    )
  }
  return (
    <AuthCard title="Create account">
      <GoogleButton onToken={(t) => { setError(''); google.mutate(t) }} />
      <form className="space-y-3" onSubmit={handleSubmit((v) => { setError(''); m.mutate(v) })}>
        <Field label="Email">
          <input className={input} type="email" autoComplete="username" required {...register('email')} />
        </Field>
        <Field label="Password">
          <input className={input} type="password" autoComplete="new-password" required minLength={8} {...register('password')} />
        </Field>
        <ErrorText>{error}</ErrorText>
        <button className={`${btn} w-full`} disabled={m.isPending}>Create account</button>
      </form>
      <Link className="text-sm underline" to="/login">Already have an account?</Link>
    </AuthCard>
  )
}
