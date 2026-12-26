import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { api } from '../../shared/api/client'
import { useAuth } from '../../shared/auth/AuthContext'
import { money, when } from '../../shared/format'
import { Badge, btnGhost } from '../../shared/components/ui'

const STATUS = { connected: ['green', 'Connected'], needs_attention: ['amber', 'Needs attention'], disconnected: ['grey', 'Disconnected'] }
const iso = (d) => d.toISOString().slice(0, 10)
const daysAgo = (n) => iso(new Date(Date.now() - n * 86400000))
const DAYS = 14

function Tile({ label, value, hint, tone = '' }) {
  return (
    <div className="relative overflow-hidden rounded-2xl border border-slate-200 bg-white p-5 shadow-sm transition hover:shadow-md">
      <span className="absolute inset-y-0 left-0 w-1.5 bg-lavender-deep" />
      <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">{label}</p>
      <p className={`mt-2 text-3xl font-semibold tracking-tight ${tone}`}>{value}</p>
      {hint && <p className="mt-1 text-xs text-slate-500">{hint}</p>}
    </div>
  )
}

function Card({ title, action, children }) {
  return (
    <div className="h-full rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
      <div className="mb-4 flex items-center justify-between">
        <h2 className="font-semibold text-slate-800">{title}</h2>
        {action}
      </div>
      {children}
    </div>
  )
}

// Daily sales as plain bars. Missing days count as zero so the shape of the fortnight is honest.
function SalesBars({ rows, fmt }) {
  const byDay = Object.fromEntries(rows.map((r) => [r.key, Number(r.revenue)]))
  const days = Array.from({ length: DAYS }, (_, i) => daysAgo(DAYS - 1 - i))
  const values = days.map((d) => byDay[d] ?? 0)
  const max = Math.max(...values, 1)
  const W = 560, H = 140, gap = 6, bw = (W - gap * (DAYS - 1)) / DAYS
  return (
    <svg viewBox={`0 0 ${W} ${H + 22}`} role="img" aria-label="Sales per day, last 14 days" className="h-44 w-full">
      {days.map((d, i) => {
        const h = Math.max((values[i] / max) * H, values[i] ? 3 : 1)
        const x = i * (bw + gap)
        return (
          <g key={d}>
            <rect x={x} y={H - h} width={bw} height={h} rx="4" className={values[i] ? (i === DAYS - 1 ? 'fill-mocha' : 'fill-lavender-deep') : 'fill-slate-200'}>
              <title>{`${d}: ${fmt(values[i])}`}</title>
            </rect>
            {(i % 3 === 0 || i === DAYS - 1) && (
              <text x={x + bw / 2} y={H + 16} textAnchor="middle" className="fill-slate-500 text-[10px]">{d.slice(5)}</text>
            )}
          </g>
        )
      })}
    </svg>
  )
}

function Attention({ to, count, label, tone }) {
  if (!count) return null
  return (
    <li>
      <Link to={to} className="flex items-center justify-between rounded-lg bg-slate-50 px-3 py-2.5 text-sm transition hover:bg-lavender">
        <span>{label}</span><Badge tone={tone}>{count}</Badge>
      </Link>
    </li>
  )
}

export default function DashboardPage() {
  const { workspace } = useAuth()
  const qc = useQueryClient()
  const start = daysAgo(DAYS - 1), end = daysAgo(0)
  const cur = workspace.currency ?? 'USD'
  const m = (v) => money(v, cur)
  const mm = (v) => (v == null ? '—' : m(v))

  const alerts = useQuery({ queryKey: ['notifications', workspace.id], queryFn: () => api.get('/notifications/').then((r) => r.data.results), refetchInterval: 30000 })
  const channels = useQuery({ queryKey: ['channels', workspace.id], queryFn: () => api.get('/channels/').then((r) => r.data.results) })
  const daily = useQuery({ queryKey: ['dash-daily', workspace.id], queryFn: () => api.get('/reports/profit/', { params: { start, end, group_by: 'date' } }).then((r) => r.data), retry: false })
  const byChannel = useQuery({ queryKey: ['dash-channel', workspace.id], queryFn: () => api.get('/reports/sales/', { params: { start, end, group_by: 'channel' } }).then((r) => r.data), retry: false })
  const products = useQuery({ queryKey: ['dash-products', workspace.id], queryFn: () => api.get('/reports/products/', { params: { start, end } }).then((r) => r.data), retry: false })
  const buybox = useQuery({ queryKey: ['dash-buybox', workspace.id], queryFn: () => api.get('/buybox/').then((r) => r.data), retry: false })
  const approvals = useQuery({ queryKey: ['dash-approvals', workspace.id], queryFn: () => api.get('/approvals/', { params: { status: 'pending' } }).then((r) => r.data), retry: false })
  const readAll = useMutation({ mutationFn: () => api.post('/notifications/read-all/'), onSuccess: () => qc.invalidateQueries({ queryKey: ['notifications'] }) })

  const unread = (alerts.data ?? []).filter((a) => !a.read)
  const totals = daily.data?.totals
  const channelRows = (byChannel.data?.rows ?? []).slice().sort((a, b) => Number(b.revenue) - Number(a.revenue))
  const topRevenue = Math.max(...channelRows.map((r) => Number(r.revenue)), 1)
  const pending = approvals.data?.count ?? approvals.data?.results?.length ?? 0
  const broken = (channels.data ?? []).filter((c) => c.status !== 'connected').length
  const hasAttention = pending || broken || products.data?.out_of_stock?.length || products.data?.loss_making?.length

  return (
    <section className="space-y-6">
      <div className="rounded-2xl bg-gradient-to-br from-mocha-dark via-mocha to-slate-700 p-6 text-white shadow-lg shadow-mocha/20 md:p-8">
        <p className="text-xs font-semibold uppercase tracking-widest text-lavender/80">Overview</p>
        <h1 className="mt-1 text-3xl font-semibold">Dashboard</h1>
        <p className="mt-1 text-sm text-slate-200">Last {DAYS} days in {workspace.name}.</p>
        <div className="mt-5 flex flex-wrap gap-2">
          <Link className="rounded-lg bg-lavender px-4 py-2 text-sm font-semibold text-mocha-dark transition hover:bg-white" to="/products">Add products</Link>
          <Link className="rounded-lg border border-white/30 px-4 py-2 text-sm font-medium text-white transition hover:bg-white/10" to="/channels">Connect a channel</Link>
          <Link className="rounded-lg border border-white/30 px-4 py-2 text-sm font-medium text-white transition hover:bg-white/10" to="/reports">Open reports</Link>
        </div>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Tile label="Sales" value={totals ? m(totals.revenue) : '—'} hint={`${DAYS}-day total`} />
        <Tile label="Profit" value={totals ? m(totals.profit) : '—'} tone={totals && Number(totals.profit) < 0 ? 'text-red-700' : 'text-green-700'} hint={totals?.fees_estimated ? 'Fees are estimated' : undefined} />
        <Tile label="Orders" value={totals ? totals.orders : '—'} hint={totals ? `${totals.units} units sold` : undefined} />
        <Tile label="Channels" value={channels.isSuccess ? `${channels.data.length - broken} / ${channels.data.length}` : '—'} hint={broken ? `${broken} need attention` : 'all connected'} />
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <div className="lg:col-span-2">
          <Card title="Sales per day" action={<Link className="text-sm underline" to="/reports">Full report</Link>}>
            {daily.isSuccess ? <SalesBars rows={daily.data.rows} fmt={m} /> : <p className="text-sm text-slate-500">{daily.isError ? 'Sales are not available for your role.' : 'Loading…'}</p>}
            {daily.isSuccess && !daily.data.rows.length && <p className="text-sm text-slate-500">No orders yet in this period.</p>}
          </Card>
        </div>
        <Card title="Needs your attention">
          {alerts.isSuccess && !hasAttention && !unread.length && <p className="text-sm text-slate-500">Nothing needs your attention.</p>}
          <ul className="space-y-2">
            <Attention to="/approvals" count={pending} label="Listing changes awaiting approval" tone="amber" />
            <Attention to="/channels" count={broken} label="Channels that need attention" tone="red" />
            <Attention to="/stock" count={products.data?.out_of_stock?.length} label="Products out of stock" tone="red" />
            <Attention to="/reports" count={products.data?.loss_making?.length} label="Loss-making products" tone="amber" />
          </ul>
        </Card>
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Sales by channel">
          {byChannel.isSuccess && !channelRows.length && <p className="text-sm text-slate-500">No sales in this period.</p>}
          <ul className="space-y-3">
            {channelRows.map((r) => (
              <li key={r.key} className="text-sm">
                <div className="flex justify-between"><span className="font-medium capitalize">{r.key}</span><span>{m(r.revenue)} · {r.orders} orders</span></div>
                <div className="mt-1.5 h-2 rounded-full bg-platinum"><div className="h-2 rounded-full bg-mocha" style={{ width: `${(Number(r.revenue) / topRevenue) * 100}%` }} /></div>
              </li>
            ))}
          </ul>
        </Card>

        <Card title="Connections" action={<Link className="text-sm underline" to="/channels">Manage</Link>}>
          {channels.isSuccess && !channels.data.length && (
            <p className="text-sm text-slate-500">No channels yet. <Link className="underline" to="/channels">Connect your first channel</Link>.</p>
          )}
          <ul className="space-y-2">
            {(channels.data ?? []).map((c) => (
              <li key={c.id} className="flex items-center justify-between rounded-lg bg-slate-50 p-3 text-sm">
                <span>{c.name || c.external_key}<br /><span className="text-xs text-slate-500">last sync {when(c.last_sync)}</span></span>
                <Badge tone={STATUS[c.status][0]}>{STATUS[c.status][1]}</Badge>
              </li>
            ))}
          </ul>
        </Card>
      </div>

      {buybox.data?.checked > 0 && (
        <Card title="Amazon Buy Box" action={<span className="text-xs text-slate-500">checked {when(buybox.data.last_checked)}</span>}>
          <div className="flex flex-wrap items-center gap-6 text-sm">
            <div><p className="text-3xl font-semibold">{buybox.data.win_rate}%</p><p className="text-slate-500">of {buybox.data.checked} offers hold the Buy Box</p></div>
            <div><p className="text-xl font-semibold text-green-700">{buybox.data.won}</p><p className="text-slate-500">winning</p></div>
            <div><p className="text-xl font-semibold text-red-700">{buybox.data.lost}</p><p className="text-slate-500">lost to someone else</p></div>
            <div><p className="text-xl font-semibold text-slate-600">{buybox.data.none}</p><p className="text-slate-500">nobody has it</p></div>
          </div>
          {buybox.data.items.length > 0 && (
            <ul className="mt-4 space-y-2 text-sm">
              {buybox.data.items.slice(0, 5).map((i) => (
                <li key={i.sku} className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-slate-50 px-3 py-2">
                  <span className="min-w-0 break-words font-medium">{i.sku} <span className="font-normal text-slate-500">{i.title}</span></span>
                  <span className="whitespace-nowrap text-slate-600">{i.state === 'lost' ? `yours ${mm(i.my_price)} · winner ${mm(i.box_price)}` : 'no one holds it'}</span>
                </li>
              ))}
            </ul>
          )}
        </Card>
      )}

      <Card
        title={<>Alerts {unread.length > 0 && <Badge tone="red">{unread.length}</Badge>}</>}
        action={unread.length > 0 && <button className={btnGhost} onClick={() => readAll.mutate()}>Mark all as read</button>}
      >
        {alerts.isSuccess && !unread.length && <p className="text-sm text-slate-500">No unread alerts.</p>}
        <ul className="space-y-2">
          {unread.map((a) => (
            <li key={a.id} className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm">
              {a.message}
              <span className="ml-2 text-xs text-slate-500">{a.count > 1 ? `happened ${a.count} times · ` : ''}latest {when(a.updated_at)}</span>
            </li>
          ))}
        </ul>
      </Card>

      <div className="flex flex-wrap gap-2">
        <Link className={btnGhost} to="/listings">Edit a listing</Link>
        <Link className={btnGhost} to="/price-rules">Pricing rules</Link>
        <Link className={btnGhost} to="/orders">View orders</Link>
      </div>
    </section>
  )
}
