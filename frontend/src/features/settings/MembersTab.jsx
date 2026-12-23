import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, errorMessage } from '../../shared/api/client'
import { useAuth } from '../../shared/auth/AuthContext'
import { ErrorText, Field, btn, btnDanger, input } from '../../shared/components/ui'

const ROLES = ['owner', 'admin', 'manager', 'writer', 'client_approver', 'viewer']
const label = (r) => r.replace('_', ' ')

export default function MembersTab() {
  const { workspace, role, canManage } = useAuth()
  const qc = useQueryClient()
  const base = `/workspaces/${workspace.id}`
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const { register, handleSubmit, reset } = useForm({ defaultValues: { role: 'viewer' } })

  const members = useQuery({ queryKey: ['members', workspace.id], queryFn: () => api.get(`${base}/members/`).then((r) => r.data) })
  const invites = useQuery({
    queryKey: ['invites', workspace.id],
    queryFn: () => api.get(`${base}/invites/`).then((r) => r.data),
    enabled: canManage,
  })
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ['members'] })
    qc.invalidateQueries({ queryKey: ['invites'] })
    qc.invalidateQueries({ queryKey: ['workspaces'] })
  }
  const fail = (e) => { setNotice(''); setError(errorMessage(e)) }

  const changeRole = useMutation({
    mutationFn: ({ id, role: r }) => api.patch(`${base}/members/${id}/`, { role: r }),
    onSuccess: () => { setError(''); refresh() },
    onError: fail,
  })
  const remove = useMutation({
    mutationFn: (id) => api.delete(`${base}/members/${id}/`),
    onSuccess: () => { setError(''); refresh() },
    onError: fail,
  })
  const invite = useMutation({
    mutationFn: (v) => api.post(`${base}/invites/`, v),
    onSuccess: (r) => { setError(''); setNotice(`Invite sent to ${r.data.email}.`); reset({ email: '', role: 'viewer' }); refresh() },
    onError: fail,
  })

  return (
    <div className="space-y-6">
      <ErrorText>{error}</ErrorText>
      {notice && <p role="status" className="text-sm text-green-700">{notice}</p>}
      <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white shadow-sm"><table className="w-full min-w-[520px] text-left text-sm">
        <thead className="text-xs uppercase text-slate-500"><tr><th className="py-2">Email</th><th>Role</th><th /></tr></thead>
        <tbody>
          {(members.data ?? []).map((m) => {
            const locked = !canManage || (m.role === 'owner' && role !== 'owner')
            return (
              <tr key={m.user_id} className="border-t border-slate-100">
                <td className="py-2">{m.email}</td>
                <td>
                  <select aria-label={`Role for ${m.email}`} className="rounded border border-slate-300 px-2 py-1" value={m.role} disabled={locked}
                    onChange={(e) => changeRole.mutate({ id: m.user_id, role: e.target.value })}>
                    {ROLES.filter((r) => r !== 'owner' || role === 'owner').map((r) => <option key={r} value={r}>{label(r)}</option>)}
                  </select>
                </td>
                <td className="text-right">
                  {!locked && (
                    <button className={btnDanger} onClick={() => window.confirm(`Remove ${m.email}?`) && remove.mutate(m.user_id)}>Remove</button>
                  )}
                </td>
              </tr>
            )
          })}
        </tbody>
      </table></div>

      {canManage && (
        <div className="space-y-3">
          <h2 className="font-semibold">Invite someone</h2>
          <form className="grid max-w-2xl gap-3 sm:grid-cols-[1fr_auto_auto]" onSubmit={handleSubmit((v) => { setNotice(''); invite.mutate(v) })}>
            <Field label="Email"><input className={input} type="email" required {...register('email')} /></Field>
            <Field label="Role">
              <select className={input} {...register('role')}>
                {ROLES.filter((r) => r !== 'owner' || role === 'owner').map((r) => <option key={r} value={r}>{label(r)}</option>)}
              </select>
            </Field>
            <div className="flex items-end"><button className={btn} disabled={invite.isPending}>Send invite</button></div>
          </form>
          {invites.data?.length > 0 && (
            <ul className="text-sm text-slate-600">
              {invites.data.map((i) => <li key={i.id}>Pending: {i.email} as {label(i.role)}</li>)}
            </ul>
          )}
        </div>
      )}
    </div>
  )
}
