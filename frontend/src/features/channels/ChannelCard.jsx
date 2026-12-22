import { useState } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import { api, errorMessage } from '../../shared/api/client'
import { when } from '../../shared/format'
import { Badge, ErrorText, btn, btnDanger, btnGhost, input } from '../../shared/components/ui'
import ImportPanel from '../products/ImportPanel'

const STATUS = {
  connected: ['green', 'Connected'],
  needs_attention: ['amber', 'Needs attention'],
  disconnected: ['grey', 'Disconnected'],
}
const NAMES = { woocommerce: 'WooCommerce', shopify: 'Shopify', ebay: 'eBay', amazon: 'Amazon', bestbuy: 'Best Buy' }

export default function ChannelCard({ account: a, canManage, onChange, reconnect }) {
  const [jobId, setJobId] = useState(null)
  const [open, setOpen] = useState(false)
  const [ebayOpen, setEbayOpen] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [tone, label] = STATUS[a.status]
  const live = a.status === 'connected'
  const fail = (e) => { setNotice(''); setError(errorMessage(e)) }

  const importProducts = useMutation({
    mutationFn: () => api.post(`/channels/${a.id}/import-products/`).then((r) => r.data),
    onSuccess: (d) => { setError(''); setJobId(d.job_id) },
    onError: fail,
  })
  const syncOrders = useMutation({
    mutationFn: () => api.post(`/channels/${a.id}/sync-orders/`),
    onSuccess: () => { setError(''); setNotice('Checking for new orders…'); setTimeout(onChange, 3000) },
    onError: fail,
  })
  const disconnect = useMutation({
    mutationFn: () => api.post(`/channels/${a.id}/disconnect/`),
    onSuccess: onChange,
    onError: fail,
  })

  return (
    <div className="space-y-3 rounded border border-slate-200 bg-white p-4">
      <div className="flex items-start justify-between gap-2">
        <div>
          <h3 className="font-semibold">{a.name || a.external_key}</h3>
          <p className="text-sm text-slate-500">{NAMES[a.channel]} · last sync: {when(a.last_sync)}</p>
        </div>
        <Badge tone={tone}>{label}</Badge>
      </div>
      <ErrorText>{a.last_error}</ErrorText>
      <ErrorText>{error}</ErrorText>
      {notice && <p role="status" className="text-sm text-slate-600">{notice}</p>}

      {canManage && (
        <div className="flex flex-wrap gap-2">
          {live && <button className={btn} disabled={importProducts.isPending} onClick={() => importProducts.mutate()}>Import products</button>}
          {live && <button className={btnGhost} disabled={syncOrders.isPending} onClick={() => syncOrders.mutate()}>Check orders now</button>}
          {live && <button className={btnGhost} onClick={() => setOpen((o) => !o)}>Stock settings</button>}
          {live && a.channel === 'ebay' && <button className={btnGhost} onClick={() => setEbayOpen((o) => !o)}>eBay settings</button>}
          {a.status !== 'connected' && <button className={btn} onClick={reconnect}>Reconnect</button>}
          {a.status !== 'disconnected' && (
            <button className={btnDanger} onClick={() => window.confirm('Disconnect? Syncing stops. Your live listings stay as they are.') && disconnect.mutate()}>
              Disconnect
            </button>
          )}
        </div>
      )}
      {jobId && <ImportPanel jobId={jobId} onClose={() => setJobId(null)} />}
      {ebayOpen && live && canManage && <EbaySettings account={a} onSaved={() => { setEbayOpen(false); onChange() }} />}
      {open && live && canManage && <StockSettings account={a} onSaved={() => { setOpen(false); onChange() }} />}
    </div>
  )
}

function StockSettings({ account: a, onSaved }) {
  const s = a.settings
  const [buffer, setBuffer] = useState(String(s.buffer ?? 0))
  const [maxShown, setMaxShown] = useState(s.max_shown ?? '')
  const [counted, setCounted] = useState(s.locations ?? [])
  const [writeLoc, setWriteLoc] = useState(s.write_location ?? '')
  const [lead, setLead] = useState(s.leadtime_to_ship ?? '')
  const [error, setError] = useState('')
  const shopify = a.channel === 'shopify'

  const locations = useQuery({
    queryKey: ['locations', a.id],
    queryFn: () => api.get(`/channels/${a.id}/locations/`).then((r) => r.data),
    enabled: shopify,
  })
  const save = useMutation({
    mutationFn: () => api.patch(`/channels/${a.id}/configure/`, {
      buffer: Number(buffer || 0),
      max_shown: maxShown === '' ? null : Number(maxShown),
      ...(shopify ? { locations: counted, write_location: writeLoc } : {}),
      ...(a.channel === 'bestbuy' ? { leadtime_to_ship: lead === '' ? null : Number(lead) } : {}),
    }),
    onSuccess: onSaved,
    onError: (e) => setError(errorMessage(e)),
  })
  const toggle = (id) => setCounted((c) => (c.includes(id) ? c.filter((x) => x !== id) : [...c, id]))

  return (
    <div className="space-y-3 rounded bg-slate-50 p-3 text-sm">
      <div className="grid gap-3 sm:grid-cols-2">
        <label>
          <span className="mb-1 block font-medium">Safety buffer</span>
          <input aria-label="Safety buffer" className={input} type="number" min="0" value={buffer} onChange={(e) => setBuffer(e.target.value)} />
          <span className="text-xs text-slate-500">Units kept back from this channel.</span>
        </label>
        <label>
          <span className="mb-1 block font-medium">Maximum shown</span>
          <input aria-label="Maximum shown" className={input} type="number" min="1" placeholder="No limit" value={maxShown} onChange={(e) => setMaxShown(e.target.value)} />
        </label>
      </div>
      {a.channel === 'bestbuy' && (
        <label className="block">
          <span className="mb-1 block font-medium">Days to ship</span>
          <input aria-label="Days to ship" className={input} type="number" min="0" max="365" value={lead} onChange={(e) => setLead(e.target.value)} />
          <span className="text-xs text-slate-500">Sent with every offer. Price and stock updates replace the whole offer, so details set only in the Best Buy portal (for example discounts) are cleared.</span>
        </label>
      )}
      {shopify && (
        <div>
          <p className="mb-1 font-medium">Locations that count towards stock</p>
          {locations.isLoading && <p className="text-slate-500">Loading locations…</p>}
          <ErrorText>{locations.isError ? errorMessage(locations.error) : ''}</ErrorText>
          {(locations.data ?? []).map((l) => (
            <div key={l.id} className="flex items-center gap-3">
              <label className="flex items-center gap-1">
                <input type="checkbox" checked={counted.includes(l.id)} onChange={() => toggle(l.id)} /> {l.name}
              </label>
              <label className="flex items-center gap-1 text-slate-600">
                <input type="radio" name={`write-${a.id}`} checked={writeLoc === l.id} onChange={() => setWriteLoc(l.id)} /> stock is kept here
              </label>
            </div>
          ))}
        </div>
      )}
      <ErrorText>{error}</ErrorText>
      <button className={btn} disabled={save.isPending} onClick={() => save.mutate()}>Save settings</button>
    </div>
  )
}

const POLICY_FIELDS = [
  ['fulfillment_policy_id', 'fulfillment_policies', 'Shipping policy'],
  ['payment_policy_id', 'payment_policies', 'Payment policy'],
  ['return_policy_id', 'return_policies', 'Return policy'],
]

function EbaySettings({ account: a, onSaved }) {
  const [choice, setChoice] = useState({
    fulfillment_policy_id: a.settings.fulfillment_policy_id ?? '', payment_policy_id: a.settings.payment_policy_id ?? '',
    return_policy_id: a.settings.return_policy_id ?? '', merchant_location_key: a.settings.merchant_location_key ?? '',
  })
  const [place, setPlace] = useState({ country: '', postal_code: '' })
  const [error, setError] = useState('')
  const setup = useQuery({ queryKey: ['ebay-setup', a.id], queryFn: () => api.get(`/channels/${a.id}/ebay-setup/`).then((r) => r.data) })
  const optIn = useMutation({
    mutationFn: () => api.post(`/channels/${a.id}/ebay-opt-in/`),
    onSuccess: () => setTimeout(() => setup.refetch(), 2000),
    onError: (e) => setError(errorMessage(e)),
  })
  const addPlace = useMutation({
    mutationFn: () => api.post(`/channels/${a.id}/ebay-location/`, place).then((r) => r.data),
    onSuccess: (d) => { setChoice((c) => ({ ...c, merchant_location_key: d.merchant_location_key })); setup.refetch() },
    onError: (e) => setError(errorMessage(e)),
  })
  const save = useMutation({
    mutationFn: () => api.patch(`/channels/${a.id}/configure/`, choice),
    onSuccess: onSaved,
    onError: (e) => setError(errorMessage(e)),
  })
  const d = setup.data
  return (
    <div className="space-y-3 rounded bg-slate-50 p-3 text-sm">
      {setup.isLoading && <p className="text-slate-500">Loading your eBay settings…</p>}
      <ErrorText>{setup.isError ? errorMessage(setup.error) : ''}</ErrorText>
      {d && !d.opted_in && (
        <div className="space-y-2">
          <p>eBay business policies are not switched on for this account. They hold your shipping, payment and return rules.</p>
          <button className={btn} disabled={optIn.isPending} onClick={() => optIn.mutate()}>Switch on business policies</button>
        </div>
      )}
      {d?.opted_in && POLICY_FIELDS.map(([key, list, label]) => (
        <label key={key} className="block">
          <span className="mb-1 block font-medium">{label}</span>
          <select aria-label={label} className={input} value={choice[key]} onChange={(e) => setChoice({ ...choice, [key]: e.target.value })}>
            <option value="">Choose…</option>
            {d[list].map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
          {!d[list].length && <span className="text-xs text-slate-500">Create one in eBay first (Account, then Business policies).</span>}
        </label>
      ))}
      {d && (
        <div className="space-y-2">
          <label className="block">
            <span className="mb-1 block font-medium">Item location</span>
            <select aria-label="Item location" className={input} value={choice.merchant_location_key} onChange={(e) => setChoice({ ...choice, merchant_location_key: e.target.value })}>
              <option value="">Choose…</option>
              {d.locations.map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
            </select>
          </label>
          {!d.locations.length && (
            <div className="flex flex-wrap items-end gap-2">
              <input aria-label="Country code" className={`${input} !w-24`} maxLength={2} placeholder="US" value={place.country} onChange={(e) => setPlace({ ...place, country: e.target.value })} />
              <input aria-label="Postal code" className={`${input} !w-32`} placeholder="Postal code" value={place.postal_code} onChange={(e) => setPlace({ ...place, postal_code: e.target.value })} />
              <button className={btnGhost} disabled={addPlace.isPending} onClick={() => addPlace.mutate()}>Add location</button>
            </div>
          )}
        </div>
      )}
      <p className="text-xs text-slate-500">Listings made through this app cannot be edited in eBay Seller Hub. Edit them here.</p>
      <ErrorText>{error}</ErrorText>
      <button className={btn} disabled={save.isPending || !d?.opted_in} onClick={() => save.mutate()}>Save eBay settings</button>
    </div>
  )
}
