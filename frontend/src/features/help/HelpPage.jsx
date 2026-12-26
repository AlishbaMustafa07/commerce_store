import { Link } from 'react-router-dom'

const TOPICS = [
  ['Connect a marketplace', 'Open Marketplace Integrations, choose the channel and approve access on the marketplace.', '/channels'],
  ['Add your products', 'Import them from a connected channel, upload a CSV or add them one by one.', '/products'],
  ['Keep stock in sync', 'One stock count per SKU is sent to every connected channel.', '/stock'],
  ['See your real profit', 'Enter product costs, then check True Margin.', '/true-margin/costs'],
]

export default function HelpPage() {
  return (
    <section className="space-y-5">
      <h1 className="text-2xl font-semibold">Help Center</h1>
      <div className="grid gap-4 md:grid-cols-2">
        {TOPICS.map(([title, text, to]) => (
          <Link key={title} to={to} className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm transition hover:border-lavender-deep">
            <h2 className="font-semibold">{title}</h2>
            <p className="mt-1 text-sm text-slate-600">{text}</p>
          </Link>
        ))}
      </div>
    </section>
  )
}
