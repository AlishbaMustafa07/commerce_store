export const btn =
  'rounded-md bg-mocha px-3.5 py-1.5 text-sm font-medium text-white shadow-sm transition hover:bg-mocha-dark disabled:opacity-50'
export const btnGhost =
  'rounded-md border border-slate-300 bg-white px-3.5 py-1.5 text-sm font-medium text-slate-700 transition hover:border-lavender-deep hover:bg-lavender disabled:opacity-50'
export const btnDanger =
  'rounded border border-red-300 px-3 py-1.5 text-sm text-red-700 hover:bg-red-50 disabled:opacity-50'
export const input = 'w-full rounded-md border border-slate-300 px-3 py-1.5 text-sm focus:border-mocha focus:outline-none focus:ring-2 focus:ring-lavender-deep'

export function Field({ label, error, children }) {
  return (
    <label className="block text-sm">
      <span className="mb-1 block font-medium text-slate-700">{label}</span>
      {children}
      {error && <span className="mt-1 block text-red-600">{error}</span>}
    </label>
  )
}

export function ErrorText({ children }) {
  return children ? (
    <p role="alert" className="rounded bg-red-50 px-3 py-2 text-sm text-red-700">
      {children}
    </p>
  ) : null
}

export function AuthCard({ title, children }) {
  return (
    <div className="flex min-h-screen items-center justify-center bg-gradient-to-br from-lavender via-slate-100 to-platinum p-4">
      <div className="w-full max-w-sm space-y-4 rounded-2xl border border-slate-200 bg-white p-7 shadow-xl shadow-mocha/10">
        <div className="flex items-center gap-2">
          <span className="grid h-8 w-8 place-items-center rounded-lg bg-mocha text-sm font-bold text-lavender">M</span>
          <span className="text-sm font-semibold tracking-wide text-slate-600">Multichannel</span>
        </div>
        <h1 className="text-xl font-semibold">{title}</h1>
        {children}
      </div>
    </div>
  )
}

const BADGE = {
  green: 'bg-green-100 text-green-800',
  amber: 'bg-amber-100 text-amber-800',
  red: 'bg-red-100 text-red-800',
  grey: 'bg-platinum text-slate-600',
  blue: 'bg-lavender text-blue-800',
}

export function Badge({ tone = 'grey', children }) {
  return <span className={`inline-block self-center whitespace-nowrap rounded-full px-2.5 py-0.5 text-xs font-medium ${BADGE[tone]}`}>{children}</span>
}
