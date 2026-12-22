import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useSearchParams } from 'react-router-dom'
import { api, errorMessage } from '../../shared/api/client'
import { useAuth } from '../../shared/auth/AuthContext'
import { redirect } from '../../shared/navigation'
import { ErrorText, Field, btn, input } from '../../shared/components/ui'
import ChannelCard from './ChannelCard'

const KINDS = {
  woocommerce: { label: 'WooCommerce', field: 'store_url', placeholder: 'my-store.com', hint: 'Your store must use https. You will approve access on your store.' },
  shopify: { label: 'Shopify', field: 'shop', placeholder: 'my-shop.myshopify.com', hint: 'You will install the app on your shop.' },
  amazon: { label: 'Amazon', field: 'marketplace', hint: 'You will approve access in Seller Central. Items fulfilled by Amazon (FBA) are never changed by this app.' },
  ebay: { label: 'eBay', field: 'marketplace', hint: 'You will sign in to eBay and approve access. Listings made here cannot be edited in eBay Seller Hub, only in this app.' },
}
const AMAZON_SITES = { US: 'United States', CA: 'Canada', MX: 'Mexico', UK: 'United Kingdom', DE: 'Germany', FR: 'France', IT: 'Italy', ES: 'Spain' }
const SITES = { EBAY_US: 'United States', EBAY_GB: 'United Kingdom', EBAY_DE: 'Germany', EBAY_AU: 'Australia', EBAY_CA: 'Canada', EBAY_FR: 'France', EBAY_IT: 'Italy', EBAY_ES: 'Spain' }

export default function ChannelsPage() {
  const { workspace, canManage } = useAuth()
  const qc = useQueryClient()
  const [sp, setSp] = useSearchParams()
  const [kind, setKind] = useState('woocommerce')
  const [address, setAddress] = useState('')
  const [site, setSite] = useState('EBAY_US')
  const [error, setError] = useState('')

  const accounts = useQuery({
    queryKey: ['channels', workspace.id],
    queryFn: () => api.get('/channels/').then((r) => r.data.results),
    refetchInterval: 15000,
  })

  const connect = useMutation({
    mutationFn: ({ channel, value }) => {
      if (channel === 'amazon') localStorage.setItem('amazon_marketplace', value)
      return api.post(`/channels/${channel}/connect/`, { [KINDS[channel].field]: value }).then((r) => r.data)
    },
    onSuccess: (d) => redirect(d.authorize_url), // the channel asks the seller to approve access
    onError: (e) => setError(errorMessage(e)),
  })
  const refresh = () => qc.invalidateQueries({ queryKey: ['channels'] })

  const connected = sp.get('connected')
  const failed = sp.get('error')
  const k = KINDS[kind]
  const usesSite = kind === 'ebay' || kind === 'amazon'
  const sites = kind === 'amazon' ? AMAZON_SITES : SITES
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

      {canManage && (
        <form
          className="max-w-xl space-y-3 rounded border border-slate-200 bg-white p-4"
          onSubmit={(e) => { e.preventDefault(); setError(''); connect.mutate({ channel: kind, value: usesSite ? site : address }) }}
        >
          <h2 className="font-semibold">Connect a channel</h2>
          <div className="flex gap-2">
            {Object.entries(KINDS).map(([id, v]) => (
              <button key={id} type="button" onClick={() => { setKind(id); setAddress(''); setSite(id === 'amazon' ? 'US' : 'EBAY_US') }}
                className={`rounded border px-3 py-1 text-sm ${kind === id ? 'border-slate-900 bg-slate-900 text-white' : 'border-slate-300'}`}>
                {v.label}
              </button>
            ))}
          </div>
          {usesSite ? (
            <Field label={`${k.label} site`}>
              <select className={input} value={site} onChange={(e) => setSite(e.target.value)}>
                {Object.entries(sites).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
              </select>
            </Field>
          ) : (
            <Field label={k.field === 'shop' ? 'Shop address' : 'Store address'}>
              <input className={input} required placeholder={k.placeholder} value={address} onChange={(e) => setAddress(e.target.value)} />
            </Field>
          )}
          <p className="text-xs text-slate-500">{k.hint}</p>
          <button className={btn} disabled={connect.isPending}>Connect {k.label}</button>
        </form>
      )}

      {accounts.isLoading && <p className="text-sm text-slate-500">Loading…</p>}
      {accounts.isSuccess && !accounts.data.length && <p className="text-sm text-slate-500">No channels connected yet.</p>}
      <div className="grid gap-4 lg:grid-cols-2">
        {(accounts.data ?? []).map((a) => (
          <ChannelCard key={a.id} account={a} canManage={canManage} onChange={refresh}
            reconnect={() => connect.mutate({ channel: a.channel, value: ['ebay', 'amazon'].includes(a.channel) ? a.settings.marketplace : a.external_key })} />
        ))}
      </div>
    </section>
  )
}
