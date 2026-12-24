import { useState } from 'react'
import { Link } from 'react-router-dom'
import PublicLayout from '../PublicLayout'
import { Field, input } from '../../../shared/components/ui'
import { CHANNELS, gradeListing } from './gradeListing'

const TONE = { Strong: 'text-green-700', 'Needs work': 'text-amber-700', Weak: 'text-red-700' }

export default function ListingGraderPage() {
  const [v, setV] = useState({ channel: 'amazon', title: '', bullets: '', description: '', images: '', brand: '', barcode: '' })
  const set = (k) => (e) => setV((s) => ({ ...s, [k]: e.target.value }))
  const r = gradeListing(v)
  const groups = [...new Set(r.checks.map((c) => c.group))]
  return (
    <PublicLayout>
      <section className="mx-auto max-w-5xl px-4 pt-14">
        <Link to="/tools" className="text-sm text-slate-500 hover:text-mocha">← Free tools</Link>
        <h1 className="mt-2 text-3xl font-semibold tracking-tight text-mocha-dark">Listing grader</h1>
        <p className="mt-2 max-w-2xl text-slate-600">Paste your listing to get a score and a list of fixes. It is a quick check of the basics, not a prediction of sales or search ranking. Nothing leaves your browser.</p>
        <div className="mt-8 grid gap-6 lg:grid-cols-5">
          <div className="space-y-4 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm lg:col-span-3">
            <Field label="Channel">
              <select aria-label="Channel" className={input} value={v.channel} onChange={set('channel')}>
                {Object.entries(CHANNELS).map(([id, c]) => <option key={id} value={id}>{c.label}</option>)}
              </select>
            </Field>
            <Field label="Title"><input aria-label="Title" className={input} value={v.title} onChange={set('title')} /></Field>
            {CHANNELS[v.channel].bullets > 0 && (
              <Field label="Bullet points (one per line)"><textarea aria-label="Bullet points" className={`${input} h-28`} value={v.bullets} onChange={set('bullets')} /></Field>
            )}
            <Field label="Description"><textarea aria-label="Description" className={`${input} h-32`} value={v.description} onChange={set('description')} /></Field>
            <div className="grid gap-4 sm:grid-cols-3">
              <Field label="Number of pictures"><input aria-label="Number of pictures" className={input} type="number" min="0" value={v.images} onChange={set('images')} /></Field>
              <Field label="Brand"><input aria-label="Brand" className={input} value={v.brand} onChange={set('brand')} /></Field>
              <Field label="Barcode (UPC/EAN)"><input aria-label="Barcode" className={input} inputMode="numeric" value={v.barcode} onChange={set('barcode')} /></Field>
            </div>
          </div>
          <div className="space-y-4 lg:col-span-2">
            <div className="rounded-2xl bg-gradient-to-br from-mocha-dark to-mocha p-6 text-white shadow-sm" aria-live="polite">
              <p className="text-xs font-semibold uppercase tracking-widest text-lavender/80">Score</p>
              <p className="mt-1 text-5xl font-semibold" data-testid="score">{r.score}<span className="text-2xl text-slate-300"> / 100</span></p>
              <p className="mt-1 text-sm"><span className="rounded-full bg-lavender px-2.5 py-0.5 font-semibold text-mocha-dark">{r.grade}</span></p>
            </div>
            {groups.map((g) => (
              <div key={g} className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
                <h2 className="mb-2 text-sm font-semibold text-slate-800">{g}</h2>
                <ul className="space-y-2 text-sm">
                  {r.checks.filter((c) => c.group === g).map((c) => (
                    <li key={c.id} className="flex gap-2">
                      <span aria-hidden className={c.pass ? 'text-green-700' : TONE.Weak}>{c.pass ? '✓' : '✗'}</span>
                      <span className={c.pass ? 'text-slate-600' : 'font-medium text-slate-900'}>{c.text}</span>
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
        </div>
        <div className="mt-12 rounded-2xl bg-lavender/60 p-6 text-sm text-mocha-dark">
          Want AI to rewrite weak listings and publish them to several channels? <Link className="font-semibold underline" to="/register">Start your free trial</Link>.
        </div>
      </section>
    </PublicLayout>
  )
}
