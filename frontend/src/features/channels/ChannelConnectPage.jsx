import { useState } from 'react'
import { Link, Navigate, useLocation, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { useMutation } from '@tanstack/react-query'
import { api, errorMessage } from '../../shared/api/client'
import { useAuth } from '../../shared/auth/AuthContext'
import { redirect } from '../../shared/navigation'
import { ErrorText, Field, btn, input } from '../../shared/components/ui'
import ChannelLogo from '../../shared/components/ChannelLogo'
import { AMAZON_SITES, EBAY_SITES, KINDS } from './channelMeta'

// Per-channel look and wording of the sign-in page.
const LOOK = {
  amazon: { abbr: 'AMZ', box: 'border-orange-200 bg-orange-50', accent: 'from-orange-500 to-amber-400', host: 'Amazon Seller Central', cta: 'Continue to Amazon to sign in' },
  ebay: { abbr: 'EBY', box: 'border-rose-200 bg-rose-50', accent: 'from-rose-500 to-red-400', host: 'eBay', cta: 'Continue to eBay to sign in' },
  bestbuy: { abbr: 'BBY', box: 'border-blue-200 bg-blue-50', accent: 'from-blue-600 to-sky-400', host: 'your Best Buy seller portal', cta: 'Connect Best Buy' },
  shopify: { abbr: 'SHP', box: 'border-emerald-200 bg-emerald-50', accent: 'from-emerald-600 to-green-400', host: 'your Shopify admin', cta: 'Continue to Shopify to sign in' },
  woocommerce: { abbr: 'WOO', box: 'border-violet-200 bg-violet-50', accent: 'from-violet-600 to-fuchsia-400', host: 'your store', cta: 'Continue to your store to sign in' },
}

// Where a seller signs in to a channel. Amazon and eBay passwords are typed on their own sites (OAuth), never here;
// Shopify and WooCommerce ask for the store address first, Best Buy for the marketplace address and API key.
export default function ChannelConnectPage() {
  const { channel } = useParams()
  const { canManage } = useAuth()
  const [sp] = useSearchParams()
  const navigate = useNavigate()
  const [address, setAddress] = useState(sp.get('address') ?? '')
  const [apiKey, setApiKey] = useState('')
  const [consumerKey, setConsumerKey] = useState('')
  const [consumerSecret, setConsumerSecret] = useState('')
  const location = useLocation()
  const [error, setError] = useState(location.state?.error ?? '')

  const kind = KINDS[channel]
  const look = LOOK[channel]
  const sites = channel === 'amazon' ? AMAZON_SITES : EBAY_SITES
  const usesSite = channel === 'amazon' || channel === 'ebay'
  const site = sp.get('site') && sites[sp.get('site')] ? sp.get('site') : channel === 'amazon' ? 'US' : 'EBAY_US'

  const usesKeys = channel === 'woocommerce' && !!(consumerKey || consumerSecret)

  const connect = useMutation({
    mutationFn: () => {
      const value = usesSite ? site : address
      if (channel === 'amazon') localStorage.setItem('amazon_marketplace', value)
      const body = { [kind.field]: value, ...(channel === 'bestbuy' ? { api_key: apiKey } : {}), ...(usesKeys ? { consumer_key: consumerKey, consumer_secret: consumerSecret } : {}) }
      return api.post(`/channels/${channel}/connect/`, body).then((r) => r.data)
    },
    onSuccess: (d) => {
      if (d.authorize_url) return redirect(d.authorize_url) // the channel asks the seller to sign in and approve access
      setApiKey('')
      setConsumerSecret('')
      navigate(`/channels?connected=${channel}`) // pasted keys need no approval page
    },
    onError: (e) => setError(errorMessage(e)),
  })

  if (!kind) return <Navigate to="/channels" replace />
  if (!canManage) return <Navigate to="/channels" replace />

  const addressLabel = channel === 'shopify' ? 'Shop address' : channel === 'bestbuy' ? 'Marketplace address' : 'Store address'
  return (
    <section className="mx-auto max-w-md pt-4">
      <Link to="/channels" className="text-sm text-slate-500 hover:underline">← Back to channels</Link>
      <div className="mt-3 overflow-hidden rounded-3xl border border-slate-200 bg-white shadow-xl">
        <div className={`h-2 bg-gradient-to-r ${look.accent}`} />
        <form
          className="space-y-4 p-8"
          onSubmit={(e) => { e.preventDefault(); setError(''); connect.mutate() }}
        >
          <div className="flex flex-col items-center text-center">
            <ChannelLogo channel={channel} size="h-16 w-16" pad="p-3" rounded="rounded-2xl" className="border border-slate-200" />
            <h1 className="mt-4 text-2xl font-bold">Sign in to {kind.label}</h1>
            <p className="mt-1 text-sm text-slate-500">Connect your {kind.label} store to start syncing listings, stock and orders.</p>
          </div>

          {usesSite && (
            <div className="flex items-center justify-between rounded-xl border border-slate-200 bg-slate-50 px-4 py-3">
              <div>
                <p className="text-xs uppercase tracking-wide text-slate-500">Marketplace</p>
                <p className="font-semibold">{kind.label} {channel === 'ebay' ? site.replace('EBAY_', '') : site} · {sites[site]}</p>
              </div>
              <Link to={`/channels?connect=${channel}`} className="text-sm font-medium text-mocha underline">Change</Link>
            </div>
          )}
          {!usesSite && (
            <Field label={addressLabel}>
              <input className={input} required autoFocus placeholder={kind.placeholder} value={address} onChange={(e) => setAddress(e.target.value)} />
            </Field>
          )}
          {channel === 'bestbuy' && (
            <Field label="API key">
              <input className={input} type="password" required autoComplete="off" value={apiKey} onChange={(e) => setApiKey(e.target.value)} />
            </Field>
          )}
          {channel === 'woocommerce' && (
            <details className="rounded-xl border border-slate-200 bg-slate-50 px-4 py-3 text-sm">
              <summary className="cursor-pointer font-medium">Or connect with API keys</summary>
              <div className="mt-3 space-y-3">
                <p className="text-xs text-slate-500">In your store: WooCommerce → Settings → Advanced → REST API → Add key, with Read/Write permission. Paste both keys here.</p>
                <Field label="Consumer key">
                  <input className={input} autoComplete="off" placeholder="ck_…" value={consumerKey} onChange={(e) => setConsumerKey(e.target.value)} />
                </Field>
                <Field label="Consumer secret">
                  <input className={input} type="password" autoComplete="off" placeholder="cs_…" value={consumerSecret} onChange={(e) => setConsumerSecret(e.target.value)} />
                </Field>
              </div>
            </details>
          )}

          <ErrorText>{error}</ErrorText>
          <button className={`${btn} w-full py-2.5`} disabled={connect.isPending}>{connect.isPending ? 'Connecting…' : usesKeys ? 'Connect with these keys' : look.cta}</button>
          <p className="text-center text-xs text-slate-500">{kind.hint}</p>
          {channel !== 'bestbuy' && !usesKeys && (
            <p className="rounded-lg bg-slate-50 px-3 py-2 text-center text-xs text-slate-500">
              🔒 You enter your password on {look.host}, never here. We only receive permission to manage your listings.
            </p>
          )}
        </form>
      </div>
    </section>
  )
}
