import { Link } from 'react-router-dom'
import PublicLayout from './PublicLayout'

const TOOLS = [
  ['/tools/margin-calculator', 'Margin calculator', 'Enter a price, cost, shipping and channel fees to see your real profit and the lowest price that still pays.'],
  ['/tools/listing-grader', 'Listing grader', 'Paste a title, bullet points and description to get a score and a list of fixes for Amazon, eBay or any channel.'],
]

export default function ToolsPage() {
  return (
    <PublicLayout>
      <section className="mx-auto max-w-4xl px-4 pt-16">
        <h1 className="text-4xl font-semibold tracking-tight text-mocha-dark">Free tools for sellers</h1>
        <p className="mt-3 max-w-2xl text-slate-600">Use them without an account. Nothing you type is saved or sent anywhere: the maths runs in your browser.</p>
        <div className="mt-10 grid gap-5 sm:grid-cols-2">
          {TOOLS.map(([to, name, text]) => (
            <Link key={to} to={to} className="group rounded-2xl border border-slate-200 bg-white p-6 shadow-sm transition hover:border-lavender-deep hover:shadow-md">
              <h2 className="text-lg font-semibold group-hover:text-mocha">{name} →</h2>
              <p className="mt-2 text-sm text-slate-600">{text}</p>
            </Link>
          ))}
        </div>
      </section>
    </PublicLayout>
  )
}
