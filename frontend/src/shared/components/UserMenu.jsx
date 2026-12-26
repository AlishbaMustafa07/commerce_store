import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'

// Top-right of the header: notifications bell, then the signed-in person with a small menu.
export default function UserMenu({ email = '', role, onLogout, alertsTo = '/activity' }) {
  const [open, setOpen] = useState(false)
  const box = useRef(null)
  useEffect(() => {
    if (!open) return undefined
    const close = (e) => { if (e.type === 'keydown' ? e.key === 'Escape' : !box.current?.contains(e.target)) setOpen(false) }
    document.addEventListener('mousedown', close)
    document.addEventListener('keydown', close)
    return () => { document.removeEventListener('mousedown', close); document.removeEventListener('keydown', close) }
  }, [open])

  const name = email.split('@')[0].replace(/[._-]+/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase()) || 'Account'
  return (
    <div className="ml-auto flex items-center gap-2">
      <Link to={alertsTo} aria-label="Alerts" className="grid h-9 w-9 place-items-center rounded-full text-slate-600 hover:bg-slate-100">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" className="h-5 w-5" aria-hidden="true"><path d="M6 9a6 6 0 1112 0c0 6 2 7 2 7H4s2-1 2-7M10 20a2 2 0 004 0" /></svg>
      </Link>
      <div ref={box} className="relative">
        <button type="button" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen(!open)} className="flex items-center gap-2 rounded-full py-1 pl-1 pr-3 hover:bg-slate-100">
          <span className="grid h-8 w-8 place-items-center rounded-full bg-mocha font-semibold text-white shadow">{name[0]}</span>
          <span className="hidden font-semibold uppercase tracking-wide text-mocha-dark sm:inline">{name}</span>
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" className="h-4 w-4 text-slate-500" aria-hidden="true"><path d="M6 9l6 6 6-6" /></svg>
        </button>
        {open && (
          <div role="menu" className="absolute right-0 top-full z-20 mt-2 w-60 rounded-xl border border-slate-200 bg-white p-2 shadow-lg">
            <div className="px-3 py-2">
              <p className="truncate font-semibold">{email}</p>
              <p className="text-xs capitalize text-slate-500">{role}</p>
            </div>
            <Link role="menuitem" to="/settings" onClick={() => setOpen(false)} className="block rounded-lg px-3 py-2 hover:bg-slate-100">Settings</Link>
            <button role="menuitem" type="button" onClick={onLogout} className="block w-full rounded-lg px-3 py-2 text-left hover:bg-slate-100">Log out</button>
          </div>
        )}
      </div>
    </div>
  )
}
