import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, errorMessage } from '../../shared/api/client'
import { useAuth } from '../../shared/auth/AuthContext'
import { Badge, ErrorText, Field, btn, btnDanger, btnGhost, input } from '../../shared/components/ui'
import AiPanel from './AiPanel'
import ListingHealth from './ListingHealth'

const NAME = { ebay: 'eBay', amazon: 'Amazon', bestbuy: 'Best Buy', woocommerce: 'WooCommerce', shopify: 'Shopify' }
const TONE = { draft: 'grey', awaiting_approval: 'blue', publishing: 'blue', in_review: 'blue', live: 'green', error: 'red', ended: 'grey' }
const LABEL = { draft: 'Draft', awaiting_approval: 'Awaiting approval', publishing: 'Publishing…', in_review: 'In review', live: 'Live', error: 'Error', ended: 'Ended' }

export default function ListingsPage() {
  const { workspace, canEdit } = useAuth()
  const [creating, setCreating] = useState(false)
  const [editing, setEditing] = useState(null)
  const listings = useQuery({
    queryKey: ['listings', workspace.id],
    queryFn: () => api.get('/listings/').then((r) => r.data.results),
    refetchInterval: (q) => (q.state.data?.some((l) => l.status === 'publishing') ? 3000 : 20000),
  })
  return (
    <section className="space-y-4">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-semibold">Listing editor</h1>
        {canEdit && <button className={btn} onClick={() => { setEditing(null); setCreating(true) }}>New listing</button>}
      </div>
      {(creating || editing) && (
        <ListingForm key={editing?.id ?? 'new'} listing={editing} onDone={() => { setCreating(false); setEditing(null) }} />
      )}
      {listings.isLoading && <p className="text-sm text-slate-500">Loading…</p>}
      {listings.isSuccess && !listings.data.length && <p className="text-sm text-slate-500">No listings yet.</p>}
      <div className="space-y-3">
        {(listings.data ?? []).map((l) => <ListingRow key={l.id} listing={l} canEdit={canEdit} onEdit={() => { setCreating(false); setEditing(l) }} />)}
      </div>
    </section>
  )
}

function ListingRow({ listing: l, canEdit, onEdit }) {
  const qc = useQueryClient()
  const [health, setHealth] = useState(false)
  const [error, setError] = useState('')
  const [problems, setProblems] = useState([])
  const [checked, setChecked] = useState(false)
  const done = () => qc.invalidateQueries({ queryKey: ['listings'] })
  const mutation = (path, after) => ({
    mutationFn: () => api.post(`/listings/${l.id}/${path}/`).then((r) => r.data),
    onSuccess: (d) => { setError(''); after?.(d); done() },
    onError: (e) => { const p = e.response?.data?.problems; if (p) setProblems(p); else setError(errorMessage(e)) },
  })
  const validate = useMutation(mutation('validate', (d) => { setProblems(d.problems); setChecked(true) }))
  const publish = useMutation(mutation('publish', () => setProblems([])))
  const end = useMutation(mutation('end'))
  const live = l.status === 'live'
  return (
    <div className="space-y-2 rounded border border-slate-200 bg-white p-4">
      <div className="flex items-start justify-between gap-2">
        <div>
          <h3 className="font-semibold">{l.content?.title || `Listing ${l.id}`}</h3>
          <p className="text-sm text-slate-500">{NAME[l.channel]} · {l.variants.length} variant{l.variants.length === 1 ? '' : 's'}{l.content?.ebay_listing_id ? ` · eBay item ${l.content.ebay_listing_id}` : ''}{l.status === 'in_review' ? ' · The channel is checking this item; it can take a few minutes' : ''}</p>
        </div>
        <Badge tone={TONE[l.status]}>{LABEL[l.status]}</Badge>
      </div>
      {l.errors?.length > 0 && <ul className="list-disc rounded bg-red-50 py-2 pl-7 pr-3 text-sm text-red-700">{l.errors.map((m) => <li key={m}>{m}</li>)}</ul>}
      {problems.length > 0 && <ul aria-label="Problems" className="list-disc rounded bg-amber-50 py-2 pl-7 pr-3 text-sm text-amber-800">{problems.map((m) => <li key={m}>{m}</li>)}</ul>}
      {checked && !problems.length && <p role="status" className="text-sm text-green-700">Ready to publish.</p>}
      <ErrorText>{error}</ErrorText>
      <div className="flex flex-wrap gap-2">
        <button className={btnGhost} aria-expanded={health} onClick={() => setHealth((h) => !h)}>{health ? 'Hide details' : 'Why / pictures / schedule'}</button>
      </div>
      {health && <ListingHealth listing={l} canEdit={canEdit} />}
      {canEdit && (
        <div className="flex flex-wrap gap-2">
          {l.status !== 'publishing' && <button className={btnGhost} onClick={onEdit}>Edit</button>}
          {!live && l.status !== 'publishing' && <button className={btnGhost} onClick={() => validate.mutate()}>Check</button>}
          {!live && l.status !== 'publishing' && <button className={btn} onClick={() => publish.mutate()}>{l.status === 'ended' ? 'Relist' : 'Publish'}</button>}
          {live && <button className={btnDanger} onClick={() => window.confirm('End this listing? The offer is removed from the channel.') && end.mutate()}>End listing</button>}
        </div>
      )}
    </div>
  )
}

function ListingForm({ listing, onDone }) {
  const { canEdit } = useAuth()
  const qc = useQueryClient()
  const c = listing?.content ?? {}
  const [account, setAccount] = useState(listing?.channel_account ?? '')
  const [productId, setProductId] = useState(listing?.product ?? '')
  const [title, setTitle] = useState(c.title ?? '')
  const [description, setDescription] = useState(c.description ?? '')
  const [categoryId, setCategoryId] = useState(c.category_id ?? '')
  const [aspects, setAspects] = useState(c.aspects ?? {})
  const [productType, setProductType] = useState(c.product_type ?? '')
  const [brand, setBrand] = useState(c.brand ?? '')
  const [bullets, setBullets] = useState((c.bullets ?? []).join('\n'))
  const [attributes, setAttributes] = useState(c.attributes ?? {})
  const [bbProductId, setBbProductId] = useState(c.product_id ?? '')
  const [prices, setPrices] = useState(Object.fromEntries((listing?.variants ?? []).map((v) => [v.variant, v.price ?? ''])))
  const [q, setQ] = useState('')
  const [error, setError] = useState('')

  const accounts = useQuery({
    queryKey: ['channels-sell'],
    queryFn: () => api.get('/channels/').then((r) => r.data.results.filter((x) => ['ebay', 'amazon', 'bestbuy'].includes(x.channel) && x.status === 'connected')),
  })
  const channel = (accounts.data ?? []).find((a) => a.id === Number(account))?.channel ?? listing?.channel
  const ebay = channel === 'ebay'
  const amazon = channel === 'amazon'
  const bestbuy = channel === 'bestbuy'
  const products = useQuery({ queryKey: ['products-pick'], queryFn: () => api.get('/products/', { params: { page_size: 100 } }).then((r) => r.data.results) })
  const product = (products.data ?? []).find((p) => p.id === Number(productId))
  const suggestions = useQuery({
    queryKey: ['channel-search', account, channel, q], enabled: Boolean(account) && q.length >= 2 && Boolean(channel),
    queryFn: () => api.get(`/channels/${account}/${ebay ? 'ebay-categories' : 'amazon-product-types'}/`, { params: { q } }).then((r) => r.data),
  })
  const specifics = useQuery({
    queryKey: ['ebay-aspects', account, categoryId], enabled: Boolean(account && categoryId) && ebay,
    queryFn: () => api.get(`/channels/${account}/ebay-aspects/`, { params: { category_id: categoryId } }).then((r) => r.data),
  })
  const required = useQuery({
    queryKey: ['amazon-attributes', account, productType], enabled: Boolean(account && productType) && amazon,
    queryFn: () => api.get(`/channels/${account}/amazon-attributes/`, { params: { product_type: productType } }).then((r) => r.data),
  })
  const pick = (p) => {
    setProductId(p)
    const found = (products.data ?? []).find((x) => x.id === Number(p))
    if (found && !listing) { setTitle(found.title.slice(0, ebay ? 80 : 200)); setDescription(found.description || ''); setBrand(found.brand || '') }
  }
  const save = useMutation({
    mutationFn: () => {
      const content = bestbuy
        ? { title, ...(bbProductId ? { product_id: bbProductId, product_id_type: 'SKU' } : {}) }
        : ebay
        ? { title, description, category_id: categoryId, condition: 'NEW', aspects }
        : { title, description, product_type: productType, brand, bullets: bullets.split('\n').map((b) => b.trim()).filter(Boolean), attributes }
      const body = {
        product: Number(productId), channel_account: Number(account), content,
        variants: product.variants.filter((v) => prices[v.id] !== undefined && prices[v.id] !== '').map((v) => ({ variant: v.id, price: prices[v.id] })),
      }
      return listing ? api.patch(`/listings/${listing.id}/`, body) : api.post('/listings/', body)
    },
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['listings'] }); onDone() },
    onError: (e) => setError(errorMessage(e)),
  })
  const setAspect = (name, value) => setAspects((a) => ({ ...a, [name]: value ? [value] : [] }))

  return (
    <form className="space-y-3 rounded border border-slate-200 bg-white p-4" onSubmit={(e) => { e.preventDefault(); setError(''); save.mutate() }}>
      <h2 className="font-semibold">{listing ? 'Edit listing' : 'New listing'}</h2>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Channel account">
          <select className={input} required disabled={Boolean(listing)} value={account} onChange={(e) => setAccount(e.target.value)}>
            <option value="">Choose…</option>
            {(accounts.data ?? []).map((a) => <option key={a.id} value={a.id}>{NAME[a.channel]} · {a.name || a.external_key}</option>)}
          </select>
        </Field>
        <Field label="Product">
          <select className={input} required disabled={Boolean(listing)} value={productId} onChange={(e) => pick(e.target.value)}>
            <option value="">Choose…</option>
            {(products.data ?? []).map((p) => <option key={p.id} value={p.id}>{p.title}</option>)}
          </select>
        </Field>
      </div>
      {canEdit && channel && productId && (
        <AiPanel listing={listing} productId={productId} accountId={account} onUse={(p) => {
          setTitle(p.title)
          if (!bestbuy) setDescription(p.description)
          if (amazon) { setBullets((p.bullets ?? []).join('\n')); setAttributes((a) => ({ ...a, ...(p.attributes ?? {}) })) }
          if (ebay && p.attributes) setAspects((a) => ({ ...a, ...Object.fromEntries(Object.entries(p.attributes).map(([k, v]) => [k, [v]])) }))
        }} />
      )}
      <Field label={`Title (${title.length}/${ebay ? 80 : 200})`}>
        <input className={input} required maxLength={ebay ? 80 : 200} value={title} onChange={(e) => setTitle(e.target.value)} />
      </Field>
      {!bestbuy && <Field label="Description">
        <textarea className={input} rows={4} value={description} onChange={(e) => setDescription(e.target.value)} />
      </Field>}

      {bestbuy && (
        <div className="space-y-2">
          <p className="text-sm text-slate-600">Best Buy sells products from its own catalog. Your offer is matched to the product by the barcode (UPC or EAN) on each variant. Only fill the field below when you have no barcode.</p>
          <Field label="Best Buy product ID (optional)">
            <input className={input} value={bbProductId} onChange={(e) => setBbProductId(e.target.value)} />
          </Field>
        </div>
      )}

      {(ebay || amazon) && (
        <div className="space-y-1">
          <Field label={ebay ? 'eBay category' : 'Amazon product type'}>
            <input className={input} placeholder={ebay ? 'Search, for example “coffee mug”' : 'Search, for example “mug”'} value={q} onChange={(e) => setQ(e.target.value)} />
          </Field>
          {(ebay ? categoryId : productType) && <p className="text-sm">Chosen: <strong>{ebay ? categoryId : productType}</strong></p>}
          <ErrorText>{suggestions.isError ? errorMessage(suggestions.error) : ''}</ErrorText>
          <ul className="text-sm">
            {(suggestions.data ?? []).map((s) => ebay ? (
              <li key={s.id}><button type="button" className="text-left underline" onClick={() => { setCategoryId(s.id); setQ('') }}>{s.name}</button> <span className="text-slate-500">{s.path}</span></li>
            ) : (
              <li key={s.name}><button type="button" className="text-left underline" onClick={() => { setProductType(s.name); setQ('') }}>{s.display_name}</button> <span className="text-slate-500">{s.name}</span></li>
            ))}
          </ul>
        </div>
      )}

      {ebay && specifics.data && (
        <div className="space-y-2">
          <p className="text-sm font-medium">Item specifics</p>
          <div className="grid gap-2 sm:grid-cols-2">
            {specifics.data.filter((s) => !(product?.variants ?? []).some((v) => s.name in (v.options ?? {}))).slice(0, 30).map((s) => (
              <label key={s.name} className="block text-sm">
                <span className="mb-1 block">{s.name}{s.required ? ' *' : ''}</span>
                <input aria-label={s.name} className={input} list={`dl-${s.name}`} required={s.required} value={(aspects[s.name] ?? [''])[0] ?? ''} onChange={(e) => setAspect(s.name, e.target.value)} />
                {s.values.length > 0 && <datalist id={`dl-${s.name}`}>{s.values.slice(0, 50).map((v) => <option key={v} value={v} />)}</datalist>}
              </label>
            ))}
          </div>
        </div>
      )}

      {amazon && (
        <div className="space-y-3">
          <Field label="Brand">
            <input className={input} required value={brand} onChange={(e) => setBrand(e.target.value)} />
          </Field>
          <Field label="Bullet points (one per line, up to 5)">
            <textarea className={input} rows={4} value={bullets} onChange={(e) => setBullets(e.target.value)} />
          </Field>
          {required.isError && <ErrorText>{errorMessage(required.error)}</ErrorText>}
          {required.data && (
            <div className="space-y-2">
              <p className="text-sm font-medium">Details Amazon asks for in this category</p>
              <div className="grid gap-2 sm:grid-cols-2">
                {required.data.filter((a) => a.required && !a.managed && !(product?.variants ?? []).some((v) => a.name in (v.options ?? {}))).map((a) => (
                  <label key={a.name} className="block text-sm">
                    <span className="mb-1 block">{a.title} *</span>
                    <input aria-label={a.title} className={input} required value={typeof attributes[a.name] === 'string' ? attributes[a.name] : ''}
                      onChange={(e) => setAttributes({ ...attributes, [a.name]: e.target.value })} />
                  </label>
                ))}
              </div>
              <p className="text-xs text-slate-500">Each variant is listed as its own item on Amazon. Amazon variation families are not supported yet.</p>
            </div>
          )}
        </div>
      )}

      {product && (
        <div className="space-y-1">
          <p className="text-sm font-medium">Price per variant (leave empty to not sell a variant here)</p>
          {product.variants.map((v) => (
            <label key={v.id} className="flex items-center gap-2 text-sm">
              <span className="w-40 truncate">{v.sku}{Object.values(v.options ?? {}).length ? ` · ${Object.values(v.options).join(' / ')}` : ''}</span>
              <input aria-label={`Price ${v.sku}`} className={`${input} !w-28`} type="number" min="0.01" step="0.01" value={prices[v.id] ?? ''} onChange={(e) => setPrices({ ...prices, [v.id]: e.target.value })} />
            </label>
          ))}
        </div>
      )}
      <ErrorText>{error}</ErrorText>
      <div className="flex gap-2">
        <button className={btn} disabled={save.isPending}>Save draft</button>
        <button type="button" className={btnGhost} onClick={onDone}>Cancel</button>
      </div>
    </form>
  )
}
