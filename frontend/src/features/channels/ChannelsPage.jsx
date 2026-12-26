import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { api, errorMessage } from '../../shared/api/client'
import { useAuth } from '../../shared/auth/AuthContext'
import { redirect } from '../../shared/navigation'
import { ErrorText } from '../../shared/components/ui'
import ChannelCard from './ChannelCard'
import ChannelLogo from '../../shared/components/ChannelLogo'
import { AMAZON_SITES, EBAY_SITES, KINDS } from './channelMeta'

// Look of each channel's card in "Available Integrations".
const CARDS = [
  { id: 'amazon', abbr: 'AMZ', desc: 'Direct Amazon integration', tag: 'OAuth', box: 'border-orange-200 bg-orange-50 text-slate-800' },
  { id: 'ebay', abbr: 'EBY', desc: 'eBay marketplace', tag: 'OAuth', box: 'border-rose-200 bg-rose-50 text-slate-800' },
  { id: 'bestbuy', abbr: 'BBY', desc: 'Best Buy marketplace', tag: 'API key', box: 'border-blue-200 bg-blue-50 text-slate-800' },
  { id: 'shopify', abbr: 'SHP', desc: 'Your Shopify store', tag: 'Guided setup', box: 'border-emerald-200 bg-emerald-50 text-slate-800' },
  { id: 'woocommerce', abbr: 'WOO', desc: 'Self-hosted WooCommerce store', tag: 'OAuth', box: 'border-violet-200 bg-violet-50 text-slate-800' },
]
const AMAZON_REGIONS = [
  { label: 'Americas', tone: 'bg-blue-100 text-blue-700', codes: ['US', 'CA', 'MX'] },
  { label: 'Europe', tone: 'bg-emerald-100 text-emerald-700', codes: ['UK', 'DE', 'FR', 'IT', 'ES'] },
]

const MARKETPLACES = {
  amazon: {
    name: 'Amazon', names: AMAZON_SITES, regions: AMAZON_REGIONS, short: (c) => c, icon: 'bg-orange-100 text-orange-600',
    note: 'Items fulfilled by Amazon (FBA) are never changed by this app.',
    secure: "Secure OAuth connection. You'll be redirected to Amazon Seller Central to authorize. Your credentials are never stored.",
  },
  ebay: {
    name: 'eBay', names: EBAY_SITES, short: (c) => c.replace('EBAY_', ''), icon: 'bg-rose-100 text-rose-600',
    regions: [
      { label: 'Americas', tone: 'bg-blue-100 text-blue-700', codes: ['EBAY_US', 'EBAY_CA'] },
      { label: 'Europe', tone: 'bg-emerald-100 text-emerald-700', codes: ['EBAY_GB', 'EBAY_DE', 'EBAY_FR', 'EBAY_IT', 'EBAY_ES'] },
      { label: 'Asia Pacific', tone: 'bg-violet-100 text-violet-700', codes: ['EBAY_AU'] },
    ],
    note: 'Listings made here cannot be edited in eBay Seller Hub, only in this app.',
    secure: "Secure OAuth connection. You'll sign in to eBay and approve access. Your credentials are never stored.",
  },
}

function MarketplaceModal({ channel, onClose, onPick, busy, error }) {
  const m = MARKETPLACES[channel]
  useEffect(() => {
    const onKey = (e) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])
  const total = Object.keys(m.names).length
  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-black/50 p-4" onClick={onClose}>
      <div role="dialog" aria-modal="true" aria-label={`Select ${m.name} Marketplace`} className="flex max-h-[90vh] w-full max-w-3xl flex-col overflow-hidden rounded-3xl bg-white shadow-2xl" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center gap-4 px-6 pb-4 pt-6">
          <span className={`grid h-14 w-14 place-items-center rounded-2xl ${m.icon}`}>
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" className="h-7 w-7" aria-hidden="true"><circle cx="12" cy="12" r="9" /><path d="M3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18" /></svg>
          </span>
          <div className="flex-1">
            <h2 className="text-2xl font-bold">Select {m.name} Marketplace</h2>
            <p className="text-slate-500">{total} available</p>
          </div>
          <button type="button" aria-label="Close" onClick={onClose} className="grid h-10 w-10 place-items-center rounded-full bg-slate-100 text-slate-600 hover:bg-slate-200">✕</button>
        </div>
        <div className="mx-6 rounded-2xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-800">
          <p className="font-semibold">Marketplace Availability Notice</p>
          <p className="mt-1"><span className="rounded-md bg-emerald-100 px-2 py-0.5 font-semibold text-emerald-700">✓ Available</span> marketplaces are fully tested and supported. {m.note}</p>
        </div>
        <div className="mt-4 flex-1 overflow-y-auto border-t border-slate-100 px-6 pb-4">
          {m.regions.map((r) => (
            <div key={r.label} className="mt-5">
              <p className="mb-3 flex items-center gap-2"><span className={`rounded-md px-2.5 py-1 text-xs font-bold uppercase ${r.tone}`}>{r.label}</span><span className="font-semibold text-slate-400">({r.codes.length})</span></p>
              <div className="grid gap-3 sm:grid-cols-2">
                {r.codes.map((code) => (
                  <button key={code} type="button" disabled={busy} onClick={() => onPick(code)} aria-label={`${m.name} ${m.short(code)}`}
                    className="flex items-center gap-4 rounded-2xl border border-slate-300 bg-white px-4 py-4 text-left hover:border-mocha hover:bg-slate-50 disabled:opacity-60">
                    <span className="w-8 text-lg font-semibold">{m.short(code)}</span>
                    <span className="flex-1">
                      <span className="flex items-center gap-2"><span className="text-lg font-semibold">{m.name} {m.short(code)}</span><span className="rounded-md border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-xs font-semibold text-emerald-700">✓ Available</span></span>
                      <span className="text-slate-500">{m.names[code]}</span>
                    </span>
                    <span className="text-slate-400">›</span>
                  </button>
                ))}
              </div>
            </div>
          ))}
        </div>
        {busy && <p role="status" className="px-6 pb-3 text-sm text-slate-500">Taking you to {m.name} to sign in…</p>}
        {error && <p role="alert" className="mx-6 mb-3 rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>}
        <div className="flex gap-6 border-t border-slate-200 bg-slate-50 px-6 py-4 text-sm text-slate-500">
          <span className="font-semibold">Secure OAuth</span>
          <span>{m.secure}</span>
        </div>
      </div>
    </div>
  )
}

export default function ChannelsPage() {
  const { workspace, canManage } = useAuth()
  const qc = useQueryClient()
  const [sp, setSp] = useSearchParams()
  const navigate = useNavigate()
  const [error, setError] = useState('')
  const [picker, setPicker] = useState(MARKETPLACES[sp.get('connect')] ? sp.get('connect') : null) // sidebar "Connect" links open the marketplace popup

  useEffect(() => {
    const c = sp.get('connect')
    if (c && KINDS[c] && !MARKETPLACES[c]) navigate(`/channels/connect/${c}`, { replace: true })
  }, [sp, navigate])

  const accounts = useQuery({
    queryKey: ['channels', workspace.id],
    queryFn: () => api.get('/channels/').then((r) => r.data.results),
    refetchInterval: 15000,
  })

  // Only used to reconnect an existing channel with the details we already saved.
  const connect = useMutation({
    mutationFn: ({ channel, value }) => {
      if (channel === 'amazon') localStorage.setItem('amazon_marketplace', value)
      return api.post(`/channels/${channel}/connect/`, { [KINDS[channel].field]: value }).then((r) => r.data)
    },
    onSuccess: (d) => d.authorize_url && redirect(d.authorize_url),
    onError: (e) => setError(errorMessage(e)),
  })
  const refresh = () => qc.invalidateQueries({ queryKey: ['channels'] })
  // Picking a marketplace goes straight to Amazon or eBay. The sign-in page is only shown if that cannot be done, to say why.
  const pick = (code) => connect.mutate({ channel: picker, value: code }, {
    onError: (e) => navigate(`/channels/connect/${picker}?site=${code}`, { state: { error: errorMessage(e) } }),
  })

  const connected = sp.get('connected')
  const failed = sp.get('error')
  return (
    <section className="space-y-4">
      <h1 className="text-2xl font-semibold">Channels</h1>
      {connected && (
        <p role="status" className="rounded bg-green-50 px-3 py-2 text-sm text-green-800">
          {KINDS[connected]?.label ?? connected} is connected. Import its products to start syncing.
          <button className="ml-2 underline" onClick={() => setSp({})}>Dismiss</button>
        </p>
      )}
      <ErrorText>{failed || error}</ErrorText>

      <div>
        <h2 className="text-lg font-semibold">Active connections</h2>
        {accounts.isLoading && <p className="mt-2 text-sm text-slate-500">Loading…</p>}
        {accounts.isSuccess && !accounts.data.length && (
          <p className="mt-2 rounded-xl border border-slate-200 bg-white px-5 py-4 text-slate-500">No active connections yet.</p>
        )}
        <div className="mt-3 grid gap-4 lg:grid-cols-2">
          {(accounts.data ?? []).map((a) => (
            <ChannelCard key={a.id} account={a} canManage={canManage} onChange={refresh}
              reconnect={() => a.channel === 'bestbuy'
                ? navigate(`/channels/connect/bestbuy?address=${encodeURIComponent(a.external_key)}`)
                : connect.mutate({ channel: a.channel, value: ['ebay', 'amazon'].includes(a.channel) ? a.settings.marketplace : a.external_key })} />
          ))}
        </div>
      </div>

      {canManage && (
        <div className="pt-4">
          <h2 className="flex items-center gap-2 text-2xl font-bold">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinejoin="round" className="h-7 w-7 text-amber-500" aria-hidden="true"><path d="M13 2L4 14h7l-1 8 9-12h-7l1-8z" /></svg>
            Available Integrations
          </h2>
          <p className="mt-2 text-slate-500">Secure connection — guided setup, disconnect anytime</p>
          <div className="mt-5 grid gap-5 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5">
            {CARDS.map((c) => (
              <button key={c.id} type="button" aria-label={KINDS[c.id].label}
                onClick={() => (MARKETPLACES[c.id] ? setPicker(c.id) : navigate(`/channels/connect/${c.id}`))}
                className={`relative flex flex-col items-center rounded-2xl border bg-slate-50 px-4 pb-6 pt-8 text-center shadow-md transition hover:-translate-y-0.5 hover:shadow-lg border-slate-200`}>
                <span className={`absolute right-3 top-3 rounded-full px-3 py-1 text-sm font-medium ${c.tag === 'OAuth' ? 'bg-amber-100 text-amber-800' : c.tag === 'API key' ? 'bg-blue-100 text-blue-800' : 'bg-emerald-100 text-emerald-800'}`}>{c.tag}</span>
                <ChannelLogo channel={c.id} size="h-16 w-16" pad="p-3" rounded="rounded-2xl" className="border border-slate-200" />
                <span className="mt-4 text-xl font-semibold">{KINDS[c.id].label}</span>
                <span className="mt-3 text-sm text-slate-500">{c.desc}</span>
              </button>
            ))}
          </div>
        </div>
      )}

      {picker && canManage && (
        <MarketplaceModal channel={picker} busy={connect.isPending} onClose={() => setPicker(null)} onPick={pick} />
      )}
    </section>
  )
}
