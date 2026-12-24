import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, errorMessage } from '../../shared/api/client'
import { Badge, ErrorText, btn, btnGhost, input } from '../../shared/components/ui'
import { when } from '../../shared/format'

const SEVERITY = { blocker: ['red', 'Blocking'], warning: ['amber', 'Warning'], info: ['blue', 'Note'] }

// "datetime-local" works in the browser's own time zone; the server stores a moment in time.
const toLocal = (iso) => {
  if (!iso) return ''
  const d = new Date(iso)
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16)
}

function Why({ id }) {
  const q = useQuery({ queryKey: ['listing-why', id], queryFn: () => api.get(`/listings/${id}/why/`).then((r) => r.data) })
  if (q.isLoading) return <p className="text-sm text-slate-500">Checking…</p>
  if (q.isError) return <ErrorText>{errorMessage(q.error)}</ErrorText>
  const d = q.data
  return (
    <div className="space-y-2">
      <p className={`text-sm font-medium ${d.live && !d.reasons.length ? 'text-green-700' : 'text-slate-900'}`}>{d.headline}</p>
      <ul className="space-y-2">
        {d.reasons.map((r, i) => (
          <li key={i} className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-sm">
            <div className="flex items-start gap-2">
              <Badge tone={SEVERITY[r.severity][0]}>{SEVERITY[r.severity][1]}</Badge>
              <p className="font-medium">{r.message}</p>
            </div>
            <p className="mt-1 text-slate-600"><span className="font-medium text-slate-700">What to do: </span>{r.fix}</p>
            {r.channel_message && <p className="mt-1 text-xs text-slate-500">Channel said: “{r.channel_message}”</p>}
          </li>
        ))}
      </ul>
    </div>
  )
}

function Photos({ id }) {
  const [run, setRun] = useState(false)
  const q = useQuery({ queryKey: ['listing-photos', id], enabled: run, queryFn: () => api.get(`/listings/${id}/photos/`).then((r) => r.data) })
  if (!run) {
    return (
      <div className="space-y-2 text-sm">
        <p className="text-slate-600">Checks each picture against this channel's size, file type and background rules. Nothing is changed.</p>
        <button className={btnGhost} onClick={() => setRun(true)}>Check pictures</button>
      </div>
    )
  }
  if (q.isLoading) return <p className="text-sm text-slate-500">Downloading and checking the pictures…</p>
  if (q.isError) return <ErrorText>{errorMessage(q.error)}</ErrorText>
  const d = q.data
  return (
    <div className="space-y-2 text-sm">
      <p className={d.ok ? 'font-medium text-green-700' : 'font-medium text-red-700'}>{d.ok ? 'All pictures pass.' : 'Some pictures need attention.'}</p>
      {d.problems.map((p) => <p key={p} className="text-red-700">{p}</p>)}
      <ul className="space-y-2">
        {d.images.map((im, i) => (
          <li key={im.url} className="rounded-lg border border-slate-200 p-3">
            <p className="break-all font-medium">{i === 0 ? 'Main picture' : `Picture ${i + 1}`} <span className="font-normal text-slate-500">{im.width ? `${im.width}×${im.height} ${im.format}` : ''}</span></p>
            <p className="break-all text-xs text-slate-500">{im.url}</p>
            {im.ok && !im.tips.length && <p className="text-green-700">✓ Passes</p>}
            {im.problems.map((p) => <p key={p} className="text-red-700">✗ {p}</p>)}
            {im.tips.map((p) => <p key={p} className="text-amber-700">Tip: {p}</p>)}
          </li>
        ))}
      </ul>
    </div>
  )
}

function Schedule({ listing: l, canEdit }) {
  const qc = useQueryClient()
  const [at, setAt] = useState(toLocal(l.publish_at))
  const [auto, setAuto] = useState(!!l.auto_relist)
  const [error, setError] = useState('')
  const [saved, setSaved] = useState(false)
  const onSale = ['live', 'publishing', 'in_review'].includes(l.status)
  const save = useMutation({
    mutationFn: (body) => api.patch(`/listings/${l.id}/`, body).then((r) => r.data),
    onSuccess: () => { setError(''); setSaved(true); qc.invalidateQueries({ queryKey: ['listings'] }) },
    onError: (e) => { setSaved(false); setError(errorMessage(e)) },
  })
  return (
    <div className="space-y-4 text-sm">
      <div className="space-y-2">
        <h4 className="font-medium">Go live at a set time</h4>
        {l.publish_at && <p className="text-slate-600">Scheduled for {when(l.publish_at)}.</p>}
        {onSale ? <p className="text-slate-500">This listing is already on sale.</p> : (
          <div className="flex flex-wrap items-center gap-2">
            <input aria-label="Publish at" type="datetime-local" className={`${input} !w-60`} value={at} disabled={!canEdit} onChange={(e) => { setAt(e.target.value); setSaved(false) }} />
            {canEdit && <button className={btn} disabled={!at || save.isPending} onClick={() => save.mutate({ publish_at: new Date(at).toISOString() })}>Schedule</button>}
            {canEdit && l.publish_at && <button className={btnGhost} onClick={() => { setAt(''); save.mutate({ publish_at: null }) }}>Cancel schedule</button>}
          </div>
        )}
      </div>
      <label className="flex items-start gap-2">
        <input type="checkbox" className="mt-1" checked={auto} disabled={!canEdit} onChange={(e) => { setAuto(e.target.checked); setSaved(false); save.mutate({ auto_relist: e.target.checked }) }} />
        <span><span className="font-medium">Relist automatically</span><br /><span className="text-slate-500">If the channel ends this listing, put it back on sale while there is stock (at most once an hour). Ending it yourself switches this off.</span></span>
      </label>
      {saved && !error && <p role="status" className="text-green-700">Saved.</p>}
      <ErrorText>{error}</ErrorText>
    </div>
  )
}

const TABS = [['why', 'Why not live?'], ['photos', 'Pictures'], ['schedule', 'Schedule']]

export default function ListingHealth({ listing, canEdit }) {
  const [tab, setTab] = useState('why')
  return (
    <div className="mt-2 rounded-xl border border-slate-200 bg-white p-4">
      <div role="tablist" className="mb-3 flex gap-1 border-b border-slate-200">
        {TABS.map(([id, label]) => (
          <button key={id} role="tab" aria-selected={tab === id} onClick={() => setTab(id)}
            className={`-mb-px border-b-2 px-3 py-1.5 text-sm ${tab === id ? 'border-mocha font-semibold text-mocha-dark' : 'border-transparent text-slate-500 hover:text-slate-800'}`}>{label}</button>
        ))}
      </div>
      {tab === 'why' && <Why id={listing.id} />}
      {tab === 'photos' && <Photos id={listing.id} />}
      {tab === 'schedule' && <Schedule listing={listing} canEdit={canEdit} />}
    </div>
  )
}
