import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { useMutation } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { api, errorMessage } from '../../shared/api/client'
import { AuthCard, ErrorText, Field, btn, input } from '../../shared/components/ui'

export default function RegisterPage() {
  const { register, handleSubmit } = useForm()
  const [error, setError] = useState('')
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
