import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { useMutation } from '@tanstack/react-query'
import { Link, useSearchParams } from 'react-router-dom'
import { api, errorMessage } from '../../shared/api/client'
import { AuthCard, ErrorText, Field, btn, input } from '../../shared/components/ui'

export default function ResetPasswordPage() {
  const [sp] = useSearchParams()
  const token = sp.get('token')
  const { register, handleSubmit } = useForm()
  const [error, setError] = useState('')
  const m = useMutation({
    mutationFn: (v) =>
      token
        ? api.post('/auth/reset-password/confirm/', { token, password: v.password })
        : api.post('/auth/reset-password/', { email: v.email }),
    onError: (e) => setError(errorMessage(e)),
  })

  if (m.isSuccess) {
    return (
      <AuthCard title={token ? 'Password changed' : 'Check your email'}>
        <p className="text-sm text-slate-600">
          {token ? 'You can sign in with your new password.' : 'If that email has an account, we sent a reset link.'}
        </p>
        <Link className="text-sm underline" to="/login">Go to sign in</Link>
      </AuthCard>
    )
  }
  return (
    <AuthCard title={token ? 'Choose a new password' : 'Reset password'}>
      <form className="space-y-3" onSubmit={handleSubmit((v) => { setError(''); m.mutate(v) })}>
        {token ? (
          <Field label="New password">
            <input className={input} type="password" autoComplete="new-password" required minLength={8} {...register('password')} />
          </Field>
        ) : (
          <Field label="Email">
            <input className={input} type="email" required {...register('email')} />
          </Field>
        )}
        <ErrorText>{error}</ErrorText>
        <button className={`${btn} w-full`} disabled={m.isPending}>{token ? 'Change password' : 'Send reset link'}</button>
      </form>
      <Link className="text-sm underline" to="/login">Back to sign in</Link>
    </AuthCard>
  )
}
