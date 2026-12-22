import { useState } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import { api, errorMessage } from '../../shared/api/client'
import { useAuth } from '../../shared/auth/AuthContext'
import { Badge, ErrorText, Field, btn, btnGhost, input } from '../../shared/components/ui'
import JobResults from '../../shared/components/JobResults'

const NAME = { ebay: 'eBay', amazon: 'Amazon', bestbuy: 'Best Buy' }
const ACTIONS = { publish: 'Publish', update: 'Update price and stock', end: 'End', relist: 'Relist' }
const STATUS_TONE = { ready: 'green', needs_work: 'amber', skip: 'red' }
const STATUS_TEXT = { ready: 'Ready', needs_work: 'Needs work', skip: 'Skipped' }

export default function BulkPage() {
  const { workspace, canEdit } = useAuth()
  const [selected, setSelected] = useState([])
  const [filter, setFilter] = useState('')
  const [job, setJob] = useState(null)
  const [error, setError] = useState('')
  const [action, setAction] = useState('publish')
  const [target, setTarget] = useState('')
  const [preview, setPreview] = useState(null)

  const listings = useQuery({ queryKey: ['listings', workspace.id, 'all'], queryFn: () => api.get('/listings/', { params: { page_size: 200 } }).then((r) => r.data.results) })
  const accounts = useQuery({
    queryKey: ['channels-sell'],
    queryFn: () => api.get('/channels/').then((r) => r.data.results.filter((x) => ['ebay', 'amazon', 'bestbuy'].includes(x.channel) && x.status === 'connected')),
  })
  const shown = (listings.data ?? []).filter((l) => !filter || l.status === filter)
  const toggle = (id) => { setPreview(null); setSelected((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id])) }

  const run = useMutation({
    mutationFn: () => api.post('/listings/bulk/', { action, ids: selected }).then((r) => r.data),
    onSuccess: (d) => { setError(''); setJob({ id: d.job_id, title: `${ACTIONS[action]}: ${d.total} listing(s)` }) },
    onError: (e) => setError(errorMessage(e)),
  })
  const show = useMutation({
    mutationFn: () => api.post('/listings/transfer/', { listings: selected, target_account: Number(target), preview: true }).then((r) => r.data),
    onSuccess: (d) => { setError(''); setPreview(d) },
    onError: (e) => setError(errorMessage(e)),
  })
  const copy = useMutation({
    mutationFn: (publish) => api.post('/listings/transfer/', { listings: selected, target_account: Number(target), publish }).then((r) => r.data),
    onSuccess: (d) => { setError(''); setPreview(null); setJob({ id: d.job_id, title: `Copy to ${NAME[accounts.data?.find((a) => a.id === Number(target))?.channel]}: ${d.total} listing(s)` }) },
    onError: (e) => setError(errorMessage(e)),
  })

  return (
    <section className="space-y-4">
      <h1 className="text-2xl font-semibold">Bulk actions</h1>
      <p className="text-sm text-slate-600">Choose listings, then publish, update, end or relist them together, or copy them to another channel. Every listing gets its own result.</p>
      {job && <JobResults jobId={job.id} title={job.title} onClose={() => setJob(null)} refresh={['listings']} />}
      <div className="flex flex-wrap items-center gap-3 text-sm">
        <select aria-label="Show" className={`${input} !w-44`} value={filter} onChange={(e) => setFilter(e.target.value)}>
          <option value="">All statuses</option>
          {['draft', 'live', 'ended', 'error'].map((s) => <option key={s} value={s}>{s}</option>)}
        </select>
        <button className={btnGhost} onClick={() => { setPreview(null); setSelected(shown.map((l) => l.id)) }}>Select all shown</button>
        <button className={btnGhost} onClick={() => { setPreview(null); setSelected([]) }}>Clear</button>
        <span>{selected.length} selected</span>
      </div>
      {listings.isSuccess && !shown.length && <p className="text-sm text-slate-500">No listings to show.</p>}
      <ul className="max-h-80 divide-y divide-slate-100 overflow-y-auto rounded border border-slate-200 bg-white">
        {shown.map((l) => (
          <li key={l.id}>
            <label className="flex items-center gap-3 p-2 text-sm">
              <input type="checkbox" aria-label={`Select ${l.content?.title || l.id}`} checked={selected.includes(l.id)} onChange={() => toggle(l.id)} />
              <span className="flex-1 truncate">{l.content?.title || `Listing ${l.id}`}</span>
              <span className="text-slate-500">{NAME[l.channel]}</span>
              <Badge tone={l.status === 'live' ? 'green' : l.status === 'error' ? 'red' : 'grey'}>{l.status}</Badge>
            </label>
          </li>
        ))}
      </ul>
      <ErrorText>{error}</ErrorText>
      {canEdit && (
        <div className="grid gap-4 sm:grid-cols-2">
          <div className="space-y-2 rounded border border-slate-200 bg-white p-4">
            <h2 className="font-semibold">Do this to the selected listings</h2>
            <select aria-label="Action" className={input} value={action} onChange={(e) => setAction(e.target.value)}>
              {Object.entries(ACTIONS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
            <button className={btn} disabled={!selected.length || run.isPending}
              onClick={() => window.confirm(`${ACTIONS[action]} ${selected.length} listing(s)?`) && run.mutate()}>Run</button>
          </div>
          <div className="space-y-2 rounded border border-slate-200 bg-white p-4">
            <h2 className="font-semibold">Copy to another channel</h2>
            <Field label="Copy to">
              <select className={input} value={target} onChange={(e) => { setTarget(e.target.value); setPreview(null) }}>
                <option value="">Choose…</option>
                {(accounts.data ?? []).map((a) => <option key={a.id} value={a.id}>{NAME[a.channel]} · {a.name || a.external_key}</option>)}
              </select>
            </Field>
            <button className={btnGhost} disabled={!selected.length || !target || show.isPending} onClick={() => show.mutate()}>Preview</button>
          </div>
        </div>
      )}
      {preview && (
        <div className="space-y-2 rounded border border-slate-200 bg-white p-4 text-sm">
          <h2 className="font-semibold">Preview</h2>
          <p>{preview.summary.ready} ready · {preview.summary.needs_work} need work · {preview.summary.skip} skipped. Nothing has been created yet.</p>
          <ul className="max-h-96 space-y-2 overflow-y-auto">
            {preview.items.map((it) => (
              <li key={it.product} className="rounded border border-slate-100 p-2">
                <div className="flex items-center justify-between gap-2"><strong>{it.title || `Product ${it.product}`}</strong><Badge tone={STATUS_TONE[it.status]}>{STATUS_TEXT[it.status]}</Badge></div>
                {it.variants?.length > 0 && <p className="text-slate-600">{it.variants.map((v) => `${v.sku}${v.price ? ` ${v.price}` : ' (no price)'}`).join(' · ')}</p>}
                {it.flags?.length > 0 && <ul className="list-disc pl-5 text-slate-600">{it.flags.map((f) => <li key={f}>{f}</li>)}</ul>}
                {it.problems?.length > 0 && <ul className="list-disc pl-5 text-amber-800">{it.problems.map((p) => <li key={p}>{p}</li>)}</ul>}
              </li>
            ))}
          </ul>
          <div className="flex gap-2">
            <button className={btn} disabled={copy.isPending} onClick={() => copy.mutate(false)}>Create drafts</button>
            <button className={btnGhost} disabled={copy.isPending} onClick={() => window.confirm('Create and publish? Items with problems are left as drafts.') && copy.mutate(true)}>Create and publish</button>
          </div>
        </div>
      )}
    </section>
  )
}
