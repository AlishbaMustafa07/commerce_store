import { Link, NavLink } from 'react-router-dom'

const YEAR = new Date().getFullYear()
const link = ({ isActive }) => `rounded-md px-3 py-1.5 text-sm transition ${isActive ? 'bg-lavender font-semibold text-mocha-dark' : 'text-slate-600 hover:text-mocha-dark'}`

export function Logo({ light = false }) {
  return (
    <Link to="/" className="flex items-center gap-2">
      <span className="grid h-8 w-8 place-items-center rounded-lg bg-mocha text-sm font-bold text-lavender">M</span>
      <span className={`font-semibold ${light ? 'text-white' : 'text-mocha-dark'}`}>Multichannel</span>
    </Link>
  )
}

export default function PublicLayout({ children }) {
  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="sticky top-0 z-20 border-b border-slate-200 bg-white/90 backdrop-blur">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-2 px-4 py-3">
          <Logo />
          <nav aria-label="Main" className="ml-4 flex flex-wrap items-center gap-1">
            <NavLink to="/pricing" className={link}>Pricing</NavLink>
            <NavLink to="/tools" className={link}>Free tools</NavLink>
          </nav>
          <div className="ml-auto flex items-center gap-2">
            <Link to="/login" className="rounded-md px-3 py-1.5 text-sm text-slate-700 hover:bg-slate-100">Log in</Link>
            <Link to="/register" className="rounded-md bg-mocha px-4 py-1.5 text-sm font-medium text-white shadow-sm hover:bg-mocha-dark">Start free trial</Link>
          </div>
        </div>
      </header>
      <main>{children}</main>
      <footer className="mt-20 bg-gradient-to-b from-mocha-dark to-slate-950 text-slate-300">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-6 px-4 py-10 text-sm">
          <Logo light />
          <nav aria-label="Footer" className="flex flex-wrap gap-4">
            <Link className="hover:text-white" to="/pricing">Pricing</Link>
            <Link className="hover:text-white" to="/tools/margin-calculator">Margin calculator</Link>
            <Link className="hover:text-white" to="/tools/listing-grader">Listing grader</Link>
            <Link className="hover:text-white" to="/login">Log in</Link>
          </nav>
          <p className="ml-auto text-xs text-slate-400">© {YEAR} Multichannel. All rights reserved.</p>
        </div>
      </footer>
    </div>
  )
}
