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
      <nav className="flex gap-1 overflow-x-auto bg-slate-900 p-2 text-sm text-slate-200 md:w-56 md:flex-col md:overflow-visible">
        {SCREENS.filter((s) => !s.staff || me.data?.is_staff).map((s) => (
          <NavLink
            key={s.path}
            to={s.path}
            end={s.path === '/'}
            className={({ isActive }) =>
              `whitespace-nowrap rounded px-3 py-2 ${isActive ? 'bg-slate-700' : 'hover:bg-slate-800'}`
            }
          >
            {s.title}
          </NavLink>
        ))}
      </nav>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex flex-wrap items-center gap-3 border-b border-slate-200 bg-white px-4 py-2 text-sm">
          <label className="flex items-center gap-2">
            <span className="text-slate-500">Workspace</span>
            <select
              aria-label="Workspace"
              className="rounded border border-slate-300 px-2 py-1"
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
          <span className="rounded bg-slate-100 px-2 py-0.5 text-slate-600">{role}</span>
          <button className={`${btnGhost} ml-auto`} onClick={logout}>
            Log out
          </button>
        </header>
        <main className="min-w-0 flex-1 p-4 md:p-6">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
