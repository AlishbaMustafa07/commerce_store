import { useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import { api, errorMessage } from '../../shared/api/client'
import { ErrorText, Field, btn, btnGhost, input } from '../../shared/components/ui'

const LANGUAGES = ['German', 'French', 'Italian', 'Spanish', 'English']

// AI-1 to AI-6. The answer is only a proposal: it is shown next to the current text and used only when the seller clicks
// "Use this text", which fills the form. Nothing is saved or published until the seller saves the listing.
export default function AiPanel({ listing, productId, accountId, onUse }) {
  const [notes, setNotes] = useState('')
  const [photo, setPhoto] = useState('')
  const [language, setLanguage] = useState('German')
  const [result, setResult] = useState(null)
  const [score, setScore] = useState(null)
  const [error, setError] = useState('')
  const [usage, setUsage] = useState(null)

  const handle = (set) => ({
    onSuccess: (d) => { setError(''); set(d); setUsage(d.usage) },
    onError: (e) => setError(errorMessage(e)),
  })
  const generate = useMutation({
    mutationFn: () => api.post('/ai/generate/', {
      ...(listing ? { listing: listing.id } : { product: Number(productId), channel_account: Number(accountId) }),
      notes, use_images: true, ...(photo ? { photo_url: photo } : {}),
    }).then((r) => r.data),
    ...handle((d) => { setScore(null); setResult({ ...d, kind: 'generate' }) }),
  })
  const rate = useMutation({
    mutationFn: () => api.post('/ai/score/', { listing: listing.id }).then((r) => r.data),
    ...handle((d) => { setResult(null); setScore(d) }),
  })
  const translate = useMutation({
    mutationFn: () => api.post('/ai/translate/', { listing: listing.id, target_language: language }).then((r) => r.data),
    ...handle((d) => { setScore(null); setResult({ ...d, kind: 'translate' }) }),
  })
  const busy = generate.isPending || rate.isPending || translate.isPending
  const ready = Boolean(listing || (productId && accountId))

  return (
    <div className="space-y-3 rounded border border-indigo-200 bg-indigo-50 p-3 text-sm">
      <p className="font-medium">Write with AI</p>
      <p className="text-slate-600">The AI only uses what is in your product data, your notes and your photos. Anything it cannot support is left out and listed for you to check. Nothing changes until you use the text and save.</p>
      <div className="grid gap-2 sm:grid-cols-2">
        <Field label="Short notes (optional)"><input className={input} maxLength={500} value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="For example: gift for coffee lovers, made in Portugal" /></Field>
        <Field label="Photo address (optional, https)"><input className={input} value={photo} onChange={(e) => setPhoto(e.target.value)} placeholder="https://…/photo.jpg" /></Field>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <button type="button" className={btn} disabled={busy || !ready} onClick={() => generate.mutate()}>Write listing text</button>
        {listing && <button type="button" className={btnGhost} disabled={busy} onClick={() => rate.mutate()}>Score this listing</button>}
        {listing && (
          <>
            <select aria-label="Language" className={`${input} !w-32`} value={language} onChange={(e) => setLanguage(e.target.value)}>{LANGUAGES.map((l) => <option key={l}>{l}</option>)}</select>
            <button type="button" className={btnGhost} disabled={busy} onClick={() => translate.mutate()}>Translate</button>
          </>
        )}
        {busy && <span>Working…</span>}
        {usage && <span className="text-slate-500">{usage.used} of {usage.limit} AI requests used this month</span>}
      </div>
      <ErrorText>{error}</ErrorText>
      {score && (
        <div role="status" className="space-y-1">
          <p className="text-lg font-semibold">Score: {score.score}/100</p>
          {score.summary && <p>{score.summary}</p>}
          <ul className="list-disc pl-5">{score.issues.map((i, n) => <li key={n}><strong>{i.field}:</strong> {i.problem} <em>{i.fix}</em></li>)}</ul>
        </div>
      )}
      {result && <Compare result={result} onUse={(p) => { onUse(p); setResult(null) }} onDiscard={() => setResult(null)} />}
    </div>
  )
}

function Compare({ result, onUse, onDiscard }) {
  const { current = {}, proposed } = result
  const rows = [['Title', current.title, proposed.title], ['Description', current.description, proposed.description],
    ['Bullet points', (current.bullets ?? []).join('\n'), proposed.bullets.join('\n')]]
  if (proposed.attributes) rows.push(['Details', Object.entries(current.attributes ?? {}).map(([k, v]) => `${k}: ${v}`).join('\n'), Object.entries(proposed.attributes).map(([k, v]) => `${k}: ${v}`).join('\n')])
  return (
    <div className="space-y-2">
      {result.flags.length > 0 && (
        <ul aria-label="Check these" className="list-disc rounded bg-amber-50 py-2 pl-7 pr-3 text-amber-900">{result.flags.map((f, i) => <li key={i}>{f.message}</li>)}</ul>
      )}
      <div className="grid grid-cols-[6rem_1fr_1fr] gap-2 rounded bg-white p-2">
        <span /><strong>Current</strong><strong>Proposed</strong>
        {rows.map(([label, a, b]) => (
          <div key={label} className="contents">
            <span className="text-slate-500">{label}</span>
            <p className="whitespace-pre-wrap text-slate-600">{a || '—'}</p>
            <p className={`whitespace-pre-wrap ${a !== b ? 'bg-green-50' : ''}`}>{b || '—'}</p>
          </div>
        ))}
      </div>
      <div className="flex gap-2">
        <button type="button" className={btn} onClick={() => onUse(proposed)}>Use this text</button>
        <button type="button" className={btnGhost} onClick={onDiscard}>Discard</button>
      </div>
    </div>
  )
}
