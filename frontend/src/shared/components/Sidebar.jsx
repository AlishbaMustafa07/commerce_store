import { useState } from 'react'
import { NavLink, Link, useLocation } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { api } from '../api/client'
import { useAuth } from '../auth/AuthContext'

// Sidebar layout: Home, then collapsible sections of screens (some with sub-items), then the channel list.
// Paths must match the SCREENS registry in screens.js.
const SECTIONS = [
  {
    label: 'Operations',
    items: [
      { title: 'Catalog', icon: 'box', children: [
        { path: '/products', title: 'Products', icon: 'tag' },
        { path: '/listings', title: 'Listing editor', icon: 'edit' },
        { path: '/bulk', title: 'Bulk actions', icon: 'layers' },
      ] },
      { title: 'Inventory & pricing', icon: 'chart', children: [
        { path: '/stock', title: 'Stock', icon: 'stack' },
        { path: '/pricing', title: 'Pricing', icon: 'dollar' },
      ] },
      { path: '/orders', title: 'Orders', icon: 'cart' },
      { path: '/reports', title: 'Reports', icon: 'chart' },
    ],
  },
  {
    label: 'Workspace',
    items: [
      { path: '/approvals', title: 'Approvals', icon: 'check' },
      { path: '/agency', title: 'Agency board', icon: 'grid' },
      { path: '/activity', title: 'Activity', icon: 'bell' },
      { path: '/settings', title: 'Settings', icon: 'cog' },
      { path: '/admin', title: 'Super admin', icon: 'shield', staff: true },
    ],
  },
]

// The channels that exist in the app.
const CHANNELS = [
  { key: 'amazon', name: 'Amazon', badge: 'a', cls: 'bg-amber-500 text-white' },
  { key: 'ebay', name: 'eBay', badge: 'e', cls: 'bg-rose-600 text-white' },
  { key: 'bestbuy', name: 'Best Buy', badge: 'BB', cls: 'bg-blue-700 text-yellow-300' },
  { key: 'shopify', name: 'Shopify', badge: 'S', cls: 'bg-emerald-600 text-white' },
  { key: 'woocommerce', name: 'WooCommerce', badge: 'Woo', cls: 'bg-violet-600 text-white' },
]

const PATHS = {
  home: 'M3 11l9-8 9 8M5 10v10h14V10',
  box: 'M21 8l-9-5-9 5v8l9 5 9-5V8zM3 8l9 5 9-5M12 13v8',
  tag: 'M3 12V3h9l9 9-9 9-9-9zM7.5 7.5h.01',
  edit: 'M4 20h4L19 9l-4-4L4 16v4zM14 6l4 4',
  layers: 'M12 3l9 5-9 5-9-5 9-5zM3 13l9 5 9-5',
  stack: 'M4 6h16M4 12h16M4 18h16',
  dollar: 'M12 3v18M16 7.5C16 6 14.2 5 12 5S8 6 8 8s1.8 2.5 4 3 4 1 4 3-1.8 3-4 3-4-1-4-2.5',
  chart: 'M4 20V10M10 20V4M16 20v-8M22 20H2',
  cart: 'M3 4h2l2.5 11h10L20 7H6M9 20h.01M17 20h.01',
  check: 'M5 12l5 5L20 7',
  grid: 'M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z',
  bell: 'M6 9a6 6 0 1112 0c0 6 2 7 2 7H4s2-1 2-7M10 20a2 2 0 004 0',
  cog: 'M12 15a3 3 0 100-6 3 3 0 000 6zM19 12l2-1-2-4-2 .5-1.5-1L15 4H9l-.5 2.5-1.5 1L5 7l-2 4 2 1v1l-2 1 2 4 2-.5 1.5 1L9 20h6l.5-2.5 1.5-1 2 .5 2-4-2-1v-1z',
  shield: 'M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6l8-3z',
  chevron: 'M6 9l6 6 6-6',
}

function Icon({ name, className = 'h-4 w-4' }) {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" className={className} aria-hidden="true">
      <path d={PATHS[name]} />
    </svg>
  )
}

const rowBase = 'flex items-center gap-3 rounded-xl px-3 py-2 text-sm transition'
const activeRow = 'bg-lavender font-semibold text-mocha-dark shadow-sm'
const idleRow = 'text-slate-300 hover:bg-white/10 hover:text-white'
const iconBox = 'grid h-6 w-6 shrink-0 place-items-center rounded-md text-slate-400'

function Item({ item, sub }) {
  return (
    <NavLink to={item.path} className={({ isActive }) => `${rowBase} ${isActive ? `${activeRow} ${sub ? '-ml-4 pl-3' : ''}` : idleRow}`}>
      {({ isActive }) => (
        <>
          {sub && isActive && <span className="h-2.5 w-2.5 shrink-0 rounded-full border-2 border-mocha-dark" />}
          <Icon name={item.icon} className="h-4 w-4 shrink-0" />
          {item.title}
        </>
      )}
    </NavLink>
  )
}

function Parent({ item }) {
  const { pathname } = useLocation()
  const hasActive = item.children.some((c) => pathname.startsWith(c.path))
  const [open, setOpen] = useState(true)
  return (
    <div className="relative">
      {hasActive && <span className="absolute -left-3 top-2 h-6 w-1 rounded-full bg-lavender-deep" />}
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
        className={`${rowBase} w-full ${hasActive ? 'bg-white/10 font-semibold text-lavender' : idleRow}`}
      >
        <span className={iconBox}><Icon name={item.icon} /></span>
        <span className="flex-1 text-left">{item.title}</span>
        <Icon name="chevron" className={`h-4 w-4 text-slate-400 transition ${open ? '' : '-rotate-90'}`} />
      </button>
      {open && (
        <div className="ml-6 mt-2 space-y-1 border-l border-white/15 pl-4">
          {item.children.map((c) => <Item key={c.path} item={c} sub />)}
        </div>
      )}
    </div>
  )
}

function Section({ section, isStaff }) {
  const [open, setOpen] = useState(true)
  const items = section.items.filter((i) => !i.staff || isStaff)
  return (
    <div className="mt-5">
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="flex w-full items-center gap-2 px-3 pb-2 text-[11px] font-bold uppercase tracking-widest text-lavender-deep">
        <span className="h-1 w-1 rounded-full bg-lavender-deep" />
        {section.label}
        <span className="h-px flex-1 bg-white/10" />
        <Icon name="chevron" className={`h-3.5 w-3.5 transition ${open ? '' : '-rotate-90'}`} />
      </button>
      {open && <div className="space-y-1">{items.map((i) => (i.children ? <Parent key={i.title} item={i} /> : <Item key={i.path} item={i} />))}</div>}
    </div>
  )
}

function Badge({ ch }) {
  return <span className={`grid h-7 w-7 shrink-0 place-items-center rounded-lg text-[10px] font-extrabold ${ch.cls}`}>{ch.badge}</span>
}

export default function Sidebar({ isStaff, onCollapse }) {
  const { workspace } = useAuth()
  const accounts = useQuery({
    queryKey: ['channels', workspace?.id],
    queryFn: () => api.get('/channels/').then((r) => r.data.results),
    enabled: !!workspace,
    refetchInterval: 60000,
  })
  const connectedKeys = new Set((accounts.data ?? []).filter((a) => a.status === 'connected').map((a) => a.channel))
  const connected = CHANNELS.filter((c) => connectedKeys.has(c.key))
  const pending = CHANNELS.filter((c) => !connectedKeys.has(c.key))

  return (
    <nav aria-label="Main" className="hidden bg-gradient-to-b from-mocha-dark to-slate-950 p-4 text-slate-300 md:sticky md:top-0 md:flex md:h-screen md:w-64 md:shrink-0 md:flex-col md:overflow-y-auto">
      <div className="flex items-center justify-between px-2 pb-4 pt-1">
        <span className="text-base font-extrabold tracking-[0.25em] text-white">
          MULTICHANNEL <span className="text-lavender-deep">AI</span>
        </span>
        <button type="button" aria-label="Collapse sidebar" onClick={onCollapse} className="grid h-7 w-7 place-items-center rounded-md border border-white/20 text-slate-300 hover:bg-white/10">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" className="h-4 w-4"><rect x="3" y="4" width="18" height="16" rx="2" /><path d="M9 4v16M16 9l-3 3 3 3" /></svg>
        </button>
      </div>
      <div className="h-px bg-white/10" />

      <NavLink to="/" end className={({ isActive }) => `${rowBase} mt-4 ${isActive ? activeRow : idleRow}`}>
        <span className={`${iconBox} ${'text-inherit'}`}><Icon name="home" /></span>
        Home
      </NavLink>

      {SECTIONS.map((s) => <Section key={s.label} section={s} isStaff={isStaff} />)}

      {connected.length > 0 && (
        <div className="mt-6">
          <p className="flex items-center gap-2 px-3 pb-2 text-[10px] font-bold uppercase tracking-widest text-slate-400">Connected<span className="h-px flex-1 bg-white/10" /></p>
          <div className="space-y-1">
            {connected.map((c) => (
              <Link key={c.key} to="/channels" className={`${rowBase} ${idleRow}`}>
                <Badge ch={c} />
                <span className="flex-1">{c.name}</span>
                <span className="h-2 w-2 rounded-full bg-emerald-400" title="Connected" />
              </Link>
            ))}
          </div>
        </div>
      )}

      {pending.length > 0 && (
        <div className="mt-6 pb-4">
          <p className="flex items-center gap-2 px-3 pb-2 text-[10px] font-bold uppercase tracking-widest text-slate-400">Not connected yet<span className="h-px flex-1 bg-white/10" /></p>
          <div className="space-y-1">
            {pending.map((c) => (
              <Link key={c.key} to={`/channels?connect=${c.key}`} className={`${rowBase} ${idleRow}`}>
                <Badge ch={c} />
                <span className="flex-1 opacity-80">{c.name}</span>
                <span className="rounded-full bg-teal-400/20 px-2.5 py-0.5 text-[11px] font-semibold text-teal-300">Connect</span>
              </Link>
            ))}
          </div>
        </div>
      )}
    </nav>
  )
}
