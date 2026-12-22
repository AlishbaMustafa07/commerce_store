import { NavLink, Outlet } from 'react-router-dom'
import { SCREENS } from '../../screens'

export default function Layout() {
  return (
    <div className="flex min-h-screen flex-col md:flex-row">
      <nav className="flex gap-1 overflow-x-auto bg-slate-900 p-2 text-sm text-slate-200 md:w-56 md:flex-col md:overflow-visible">
        {SCREENS.map((s) => (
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
      <main className="flex-1 p-4 md:p-6">
        <Outlet />
      </main>
    </div>
  )
}
