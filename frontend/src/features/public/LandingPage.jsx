import { Link } from 'react-router-dom'
import PublicLayout from './PublicLayout'
import PlanCards from './PlanCards'

const CHANNELS = ['eBay', 'Amazon', 'Shopify', 'WooCommerce', 'Best Buy']

const PILLARS = [
  ['List', 'Put products on every channel', 'Keep one catalogue, then copy listings to another channel in bulk. Colours, sizes and other options are matched to the way each channel names them, and you preview the result before anything is sent.'],
  ['Optimize', 'Better listings, in less time', 'AI drafts titles, descriptions and translations from facts you provide, scores them, and only proposes changes. You decide what goes live. A photo check flags pictures a channel will not accept.'],
  ['Operate', 'Stock and orders that stay in step', 'When something sells on one channel, stock updates everywhere else, so you do not oversell. Orders from every channel arrive in one list, and each listing can tell you plainly why it is not live.'],
  ['Grow', 'Prices and profit you can trust', 'Set price rules with a minimum price that nothing can break. Watch the Amazon Buy Box and let the repricer follow competitors without going below your floor. See profit after fees and costs.'],
]

const AGENCY = [
  ['A workspace per client', 'Each brand has its own channel connections, catalogue and team, with a switcher to move between them.'],
  ['Client health board', 'Every client ranked Critical, Attention, Setup or Healthy, so you know who needs you first.'],
  ['Client approvals', 'Switch approvals on and changes wait until the client approves, with the live and proposed text side by side.'],
  ['Roles and activity log', 'Owner, Admin, Manager, Writer, Client approver and Viewer, and a log of who did what.'],
]

const FAQ = [
  ['Will it change my live prices?', 'Only if you turn on a price rule or the repricer, and never below the minimum price you set. Improving a listing only changes its text.'],
  ['Do I need a card to start?', 'No. The free trial starts when you create an account.'],
  ['Is my channel login safe?', 'Channel access keys are encrypted before they are stored and are never shown in the app. You can disconnect a channel at any time.'],
  ['Who can see my data?', 'Only the people in your workspace. Our support team can look in only while you have switched on support access, for a few hours, and every look is logged.'],
]

function Section({ id, eyebrow, title, children }) {
  return (
    <section id={id} className="mx-auto max-w-6xl px-4 pt-24">
      <p className="text-xs font-semibold uppercase tracking-widest text-mocha">{eyebrow}</p>
      <h2 className="mt-2 max-w-2xl text-3xl font-semibold tracking-tight text-mocha-dark">{title}</h2>
      <div className="mt-8">{children}</div>
    </section>
  )
}

export default function LandingPage() {
  return (
    <PublicLayout>
      <section className="bg-gradient-to-br from-mocha-dark via-mocha to-slate-700 text-white">
        <div className="mx-auto max-w-6xl px-4 py-20 md:py-28">
          <span className="rounded-full bg-lavender px-3 py-1 text-xs font-semibold text-mocha-dark">Early access · 14-day free trial</span>
          <h1 className="mt-5 max-w-3xl text-4xl font-semibold leading-tight tracking-tight md:text-6xl">One place to run every sales channel.</h1>
          <p className="mt-5 max-w-2xl text-lg text-slate-200">Manage products, listings, stock, prices and orders for {CHANNELS.slice(0, -1).join(', ')} and {CHANNELS.at(-1)}. See what needs attention and fix it in bulk.</p>
          <div className="mt-8 flex flex-wrap gap-3">
            <Link to="/register" className="rounded-lg bg-lavender px-6 py-3 font-semibold text-mocha-dark transition hover:bg-white">Start free trial</Link>
            <Link to="/pricing" className="rounded-lg border border-white/30 px-6 py-3 font-medium transition hover:bg-white/10">See pricing</Link>
          </div>
          <p className="mt-4 text-sm text-slate-300">No card needed. You connect your own seller accounts.</p>
          <ul className="mt-10 flex flex-wrap gap-2" aria-label="Supported channels">
            {CHANNELS.map((c) => <li key={c} className="rounded-full border border-white/20 bg-white/10 px-4 py-1.5 text-sm">{c}</li>)}
          </ul>
        </div>
      </section>

      <Section id="features" eyebrow="What it does" title="Run the whole operation, not just the listing.">
        <div className="grid gap-5 md:grid-cols-2">
          {PILLARS.map(([tag, title, text]) => (
            <article key={tag} className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
              <span className="rounded-full bg-lavender px-3 py-0.5 text-xs font-semibold text-mocha-dark">{tag}</span>
              <h3 className="mt-3 text-xl font-semibold">{title}</h3>
              <p className="mt-2 text-sm leading-relaxed text-slate-600">{text}</p>
            </article>
          ))}
        </div>
      </Section>

      <Section id="agencies" eyebrow="For agencies" title="Every client. One login.">
        <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
          {AGENCY.map(([t, d]) => (
            <div key={t} className="rounded-2xl bg-lavender/50 p-5">
              <h3 className="font-semibold text-mocha-dark">{t}</h3>
              <p className="mt-2 text-sm text-slate-700">{d}</p>
            </div>
          ))}
        </div>
      </Section>

      <Section id="tools" eyebrow="Free tools" title="Try the maths before you sign up.">
        <div className="grid gap-5 sm:grid-cols-2">
          <Link to="/tools/margin-calculator" className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm transition hover:border-lavender-deep hover:shadow-md">
            <h3 className="text-lg font-semibold">Margin calculator →</h3>
            <p className="mt-2 text-sm text-slate-600">Profit per sale after fees, ads, cost and shipping, and the lowest price that still pays.</p>
          </Link>
          <Link to="/tools/listing-grader" className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm transition hover:border-lavender-deep hover:shadow-md">
            <h3 className="text-lg font-semibold">Listing grader →</h3>
            <p className="mt-2 text-sm text-slate-600">A score and a list of fixes for your title, bullet points, description and pictures.</p>
          </Link>
        </div>
      </Section>

      <Section id="pricing" eyebrow="Pricing" title="Plans for one store, or a hundred clients.">
        <PlanCards />
      </Section>

      <Section id="faq" eyebrow="Questions" title="Things sellers ask us.">
        <div className="grid gap-4 md:grid-cols-2">
          {FAQ.map(([q, a]) => (
            <div key={q} className="rounded-2xl border border-slate-200 bg-white p-5">
              <h3 className="font-semibold">{q}</h3>
              <p className="mt-2 text-sm text-slate-600">{a}</p>
            </div>
          ))}
        </div>
      </Section>

      <section className="mx-auto mt-24 max-w-6xl px-4">
        <div className="rounded-3xl bg-gradient-to-br from-mocha-dark to-mocha px-8 py-14 text-center text-white">
          <h2 className="text-3xl font-semibold">Connect your first channel today.</h2>
          <p className="mx-auto mt-3 max-w-xl text-slate-200">Create an account, connect a store and see your products, stock and orders in one place.</p>
          <Link to="/register" className="mt-6 inline-block rounded-lg bg-lavender px-6 py-3 font-semibold text-mocha-dark transition hover:bg-white">Start free trial</Link>
        </div>
      </section>
    </PublicLayout>
  )
}
