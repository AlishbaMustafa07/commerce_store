import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, errorMessage } from '../../shared/api/client'
import { useAuth } from '../../shared/auth/AuthContext'
import { Badge, ErrorText, btn, btnGhost } from '../../shared/components/ui'
import { when } from '../../shared/format'

const STATUS = { trialing: ['Free trial', 'blue'], active: ['Active', 'green'], past_due: ['Payment overdue', 'amber'], ended: ['Ended', 'red'] }
const LIMITS = [['channels', 'Channels', 'max_channels'], ['skus', 'SKUs', 'max_skus'], ['users', 'Users', 'max_users'], ['ai_requests', 'AI requests this month', 'ai_requests']]

export default function BillingTab() {
  const { workspace, role } = useAuth()
  const qc = useQueryClient()
  const [interval, setInterval] = useState('monthly')
  const [error, setError] = useState('')
  const owner = role === 'owner'
  const [sp] = useSearchParams()
  const paid = sp.get('billing') === 'success'
  const billing = useQuery({ queryKey: ['billing', workspace.id], queryFn: () => api.get('/billing/').then((r) => r.data) })
  const invoices = useQuery({ queryKey: ['invoices', workspace.id], enabled: ['owner', 'admin'].includes(role), queryFn: () => api.get('/billing/invoices/').then((r) => r.data) })
  const refresh = () => { qc.invalidateQueries({ queryKey: ['billing'] }); qc.invalidateQueries({ queryKey: ['invoices'] }); qc.invalidateQueries({ queryKey: ['workspaces'] }) }
  const fail = (e) => setError(errorMessage(e))
  // With card payments on, choosing a plan sends you to the payment page; the plan changes only once the payment is confirmed.
  const go = (url) => window.location.assign(url)
  const choose = useMutation({
    mutationFn: (plan) => (billing.data?.card_payments
      ? api.post('/billing/checkout/', { plan, interval }).then((r) => ({ url: r.data.url }))
      : api.post('/billing/', { plan, interval })),
    onSuccess: (d) => { setError(''); if (d?.url) go(d.url); else refresh() },
    onError: fail,
  })
  const portal = useMutation({ mutationFn: () => api.post('/billing/portal/').then((r) => r.data), onSuccess: (d) => go(d.url), onError: fail })
  // Stripe confirms a payment a moment after the customer comes back, so look again a few times.
  useEffect(() => {
    if (!paid) return undefined
    const timers = [3000, 8000, 15000].map((ms) => setTimeout(() => qc.invalidateQueries({ queryKey: ['billing'] }), ms))
    return () => timers.forEach(clearTimeout)
  }, [paid, qc])
  const cancel = useMutation({ mutationFn: (undo) => api.post('/billing/cancel/', { undo }), onSuccess: () => { setError(''); refresh() }, onError: fail })
  const d = billing.data
  const sub = d?.subscription
  return (
    <div className="space-y-6 text-sm">
      <ErrorText>{billing.isError ? errorMessage(billing.error) : ''}</ErrorText>
      {d && (
        <>
          {paid && <p role="status" className="rounded bg-green-50 px-3 py-2 text-green-800">Thank you. We are confirming your payment; this page updates in a moment.</p>}
          {d.read_only && <p role="alert" className="rounded bg-red-50 px-3 py-2 text-red-800">This workspace's plan has ended, so it is read-only. Choose a plan to continue.{sub?.delete_after ? ` Your data is kept until ${when(sub.delete_after)}.` : ''}</p>}
          <div className="space-y-2 rounded border border-slate-200 bg-white p-4">
            <div className="flex items-center gap-2">
              <h2 className="font-semibold">{sub?.plan.name ?? 'No plan'}</h2>
              {sub && <Badge tone={STATUS[sub.status][1]}>{STATUS[sub.status][0]}</Badge>}
            </div>
            {sub?.status === 'trialing' && <p>Your free trial ends {when(sub.trial_ends_at)}.</p>}
            {sub && sub.status !== 'trialing' && sub.period_end && <p>{sub.cancel_at_period_end ? 'Ends' : 'Renews'} {when(sub.period_end)} · billed {sub.interval}</p>}
            <ul className="grid gap-2 sm:grid-cols-4">
              {LIMITS.map(([k, label]) => (
                <li key={k}><p className="text-slate-500">{label}</p><p className="font-medium">{d.usage[k]} of {d.limits[k]}</p><progress aria-label={label} className="w-full" max={d.limits[k]} value={Math.min(d.usage[k], d.limits[k])} /></li>
              ))}
            </ul>
            {owner && d.card_on_file && <button className={btnGhost} disabled={portal.isPending} onClick={() => portal.mutate()}>Manage card and invoices</button>}
            {owner && sub && ['active', 'past_due'].includes(sub.status) && (
              <button className={btnGhost} onClick={() => cancel.mutate(!sub.cancel_at_period_end)}>{sub.cancel_at_period_end ? 'Keep my plan' : 'Cancel at the end of the period'}</button>
            )}
          </div>
          <div className="space-y-2">
            <div className="flex items-center gap-3">
              <h2 className="font-semibold">Plans</h2>
              {['monthly', 'yearly'].map((i) => <button key={i} className={interval === i ? btn : btnGhost} onClick={() => setInterval(i)}>{i === 'monthly' ? 'Monthly' : 'Yearly'}</button>)}
            </div>
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              {d.plans.map((p) => {
                const current = sub?.plan.code === p.code && sub.status !== 'trialing' && sub.status !== 'ended' && sub.interval === interval
                return (
                  <div key={p.code} className="space-y-1 rounded border border-slate-200 bg-white p-3">
                    <h3 className="font-semibold">{p.name}</h3>
                    <p className="text-lg">{p.currency} {interval === 'yearly' ? p.price_yearly : p.price_monthly}<span className="text-sm text-slate-500"> / {interval === 'yearly' ? 'year' : 'month'}</span></p>
                    <p className="text-slate-600">{p.max_channels} channels · {p.max_skus} SKUs · {p.max_users} users · {p.ai_requests} AI requests a month</p>
                    {owner && <button className={current ? btnGhost : btn} disabled={current || choose.isPending} onClick={() => choose.mutate(p.code)}>{current ? 'Current plan' : d.card_payments ? 'Subscribe' : sub?.status === 'trialing' || !sub || sub.status === 'ended' ? 'Choose' : 'Switch'}</button>}
                  </div>
                )
              })}
            </div>
            {d.card_payments
              ? <p className="text-xs text-slate-500">You pay by card on Stripe's secure page. We never see your card number.{sub?.status === 'trialing' ? ' If you subscribe during your free trial, your card is charged when the trial ends.' : ''}</p>
              : <p className="text-xs text-slate-500">Invoices are created for each period. Card payment is not connected yet: pay an invoice as your account manager tells you.</p>}
          </div>
          <ErrorText>{error}</ErrorText>
        </>
      )}
      {invoices.data?.length > 0 && (
        <div className="space-y-2">
          <h2 className="font-semibold">Invoices</h2>
          <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white shadow-sm"><table className="w-full min-w-[520px] text-left text-sm">
            <tbody>
              {invoices.data.map((i) => (
                <tr key={i.id} className="border-t border-slate-100"><td className="p-2">{i.number}</td><td className="p-2">{i.description}</td><td className="p-2">{i.currency} {i.amount}</td><td className="p-2"><Badge tone={i.status === 'paid' ? 'green' : 'amber'}>{i.status}</Badge></td><td className="p-2">{when(i.issued_at)}</td></tr>
              ))}
            </tbody>
          </table></div>
        </div>
      )}
      {owner && <SupportAccess />}
    </div>
  )
}

function SupportAccess() {
  const qc = useQueryClient()
  const [error, setError] = useState('')
  const state = useQuery({ queryKey: ['support-access'], queryFn: () => api.get('/billing/support-access/').then((r) => r.data) })
  const after = { onSuccess: (r) => { setError(''); qc.setQueryData(['support-access'], r.data) }, onError: (e) => setError(errorMessage(e)) }
  const grant = useMutation({ mutationFn: () => api.post('/billing/support-access/', { hours: 24 }), ...after })
  const revoke = useMutation({ mutationFn: () => api.delete('/billing/support-access/'), ...after })
  return (
    <div className="space-y-2 rounded border border-slate-200 bg-white p-4">
      <h2 className="font-semibold">Support access</h2>
      <p className="text-slate-600">Let our support team look at this workspace for 24 hours. They can only view, and everything they open is written to the audit log.</p>
      {state.data?.active ? (
        <div className="flex items-center gap-3"><Badge tone="amber">Support can view until {when(state.data.expires_at)}</Badge><button className={btnGhost} onClick={() => revoke.mutate()}>Stop access now</button></div>
      ) : <button className={btnGhost} onClick={() => grant.mutate()}>Allow support for 24 hours</button>}
      <ErrorText>{error}</ErrorText>
    </div>
  )
}
