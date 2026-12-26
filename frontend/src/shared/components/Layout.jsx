import { useState } from 'react'
import { Link, NavLink, Outlet } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { api } from '../api/client'
import { SCREENS } from '../../screens'
import { useAuth } from '../auth/AuthContext'
import Sidebar from './Sidebar'

export default function Layout({ children }) {
  const { workspaces, workspace, selectWorkspace, logout, role } = useAuth()
  const [navOpen, setNavOpen] = useState(true)
  const me = useQuery({ queryKey: ['me'], queryFn: () => api.get('/auth/me/').then((r) => r.data), retry: false })
  const [menuOpen, setMenuOpen] = useState(false)
  const name = me.data?.email?.split('@')[0] ?? 'Account'
  return (
    <div className="flex min-h-screen flex-col md:flex-row">
      {navOpen && <Sidebar isStaff={!!me.data?.is_staff} onCollapse={() => setNavOpen(false)} />}
      <nav aria-label="Mobile" className="flex items-center gap-1 overflow-x-auto bg-mocha-dark p-3 text-sm text-slate-300 md:hidden">
        {SCREENS.filter((s) => !s.staff || me.data?.is_staff).map((s) => (
          <NavLink
            key={s.path}
            to={s.path}
            end={s.path === '/'}
            className={({ isActive }) => `whitespace-nowrap rounded-lg px-3 py-2 transition ${isActive ? 'bg-lavender font-semibold text-mocha-dark' : 'hover:bg-white/10 hover:text-white'}`}
          >
            {s.title}
          </NavLink>
        ))}
      </nav>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-10 flex flex-wrap items-center gap-3 border-b border-slate-200 bg-white/90 px-4 py-2.5 text-sm backdrop-blur md:px-6">
          <button type="button" aria-label="Toggle sidebar" onClick={() => setNavOpen(!navOpen)} className="hidden h-8 w-8 place-items-center rounded-md text-indigo-900 hover:bg-slate-100 md:grid">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" className="h-5 w-5"><rect x="4" y="4" width="6" height="6" rx="1.5" /><rect x="14" y="4" width="6" height="6" rx="1.5" /><rect x="4" y="14" width="6" height="6" rx="1.5" /><rect x="14" y="14" width="6" height="6" rx="1.5" /></svg>
          </button>
          <label className={`items-center gap-2 ${workspaces.length > 1 ? 'flex' : 'hidden'}`}>
            <span className="text-slate-500">Workspace</span>
            <select
              aria-label="Workspace"
              className="rounded-md border border-slate-300 bg-white px-2 py-1 focus:border-mocha focus:outline-none"
              value={workspace?.id ?? ''}
              onChange={(e) => selectWorkspace(e.target.value)}
            >
              {workspaces.map((w) => (
                <option key={w.id} value={w.id}>
                  {w.name}
                </option>
              ))}
            </select>
          </label>
          <Link to="/true-margin/alerts" aria-label="Alerts" className="ml-auto grid h-9 w-9 place-items-center rounded-full text-slate-600 hover:bg-slate-100">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" className="h-5 w-5"><path d="M6 9a6 6 0 1112 0c0 6 2 7 2 7H4s2-1 2-7M10 20a2 2 0 004 0" /></svg>
          </Link>
          <div className="relative">
            <button type="button" aria-label="Account menu" aria-expanded={menuOpen} onClick={() => setMenuOpen(!menuOpen)} className="flex items-center gap-2 rounded-full py-1 pl-1 pr-2 hover:bg-slate-100">
              <span className="grid h-8 w-8 place-items-center rounded-full bg-orange-500 text-sm font-bold uppercase text-white">{name[0]}</span>
              <span className="font-medium capitalize">{name}</span>
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" className="h-4 w-4 text-slate-500"><path d="M6 9l6 6 6-6" /></svg>
            </button>
            {menuOpen && (
              <div className="absolute right-0 top-full mt-2 w-52 rounded-xl border border-slate-200 bg-white p-1.5 shadow-lg">
                <p className="px-3 py-1.5 text-xs capitalize text-slate-500">{workspace?.name} · {role}</p>
                <Link to="/settings" onClick={() => setMenuOpen(false)} className="block rounded-lg px-3 py-2 hover:bg-slate-100">Settings</Link>
                <button type="button" onClick={logout} className="block w-full rounded-lg px-3 py-2 text-left hover:bg-slate-100">Log out</button>
              </div>
            )}
          </div>
        </header>
        <main className="min-w-0 flex-1 p-4 md:p-8">
          {children ?? <Outlet />}
        </main>
      </div>
    </div>
  )
}
