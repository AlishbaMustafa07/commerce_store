import { NavLink, Outlet } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { api } from '../api/client'
import { SCREENS } from '../../screens'
import { useAuth } from '../auth/AuthContext'
import { btnGhost } from './ui'

export default function Layout() {
  const { workspaces, workspace, selectWorkspace, logout, role } = useAuth()
  const me = useQuery({ queryKey: ['me'], queryFn: () => api.get('/auth/me/').then((r) => r.data), retry: false })
  return (
    <div className="flex min-h-screen flex-col md:flex-row">
      <nav className="flex items-center gap-1 overflow-x-auto bg-gradient-to-b from-mocha-dark to-slate-950 p-3 text-sm text-slate-300 md:sticky md:top-0 md:h-screen md:w-60 md:flex-col md:items-stretch md:overflow-y-auto">
        <div className="hidden items-center gap-2 px-2 pb-5 pt-2 md:flex">
          <span className="grid h-9 w-9 place-items-center rounded-xl bg-lavender text-base font-bold text-mocha-dark">M</span>
          <div className="leading-tight">
            <p className="font-semibold text-white">Multichannel</p>
            <p className="text-xs text-slate-400">Listing platform</p>
          </div>
        </div>
        {SCREENS.filter((s) => !s.staff || me.data?.is_staff).map((s) => (
          <NavLink
            key={s.path}
            to={s.path}
            end={s.path === '/'}
            className={({ isActive }) =>
              `whitespace-nowrap rounded-lg px-3 py-2 transition ${
                isActive ? 'bg-lavender font-semibold text-mocha-dark shadow-sm' : 'hover:bg-white/10 hover:text-white'
              }`
            }
          >
            {s.title}
          </NavLink>
        ))}
      </nav>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-10 flex flex-wrap items-center gap-3 border-b border-slate-200 bg-white/90 px-4 py-2.5 text-sm backdrop-blur md:px-6">
          <label className="flex items-center gap-2">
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
          <span className="rounded-full bg-lavender px-2.5 py-0.5 text-xs font-medium capitalize text-mocha-dark">{role}</span>
          <button className={`${btnGhost} ml-auto`} onClick={logout}>
            Log out
          </button>
        </header>
        <main className="min-w-0 flex-1 p-4 md:p-8">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
