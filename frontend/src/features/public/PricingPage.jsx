import PublicLayout from './PublicLayout'
import PlanCards from './PlanCards'

const FAQ = [
  ['Do I need a card to try it?', 'No. The free trial starts when you create an account. You choose a plan, and add a card, only when you want to keep going.'],
  ['What happens when the trial ends?', 'Your workspace becomes read-only and your data is kept for 30 days, so you can pick a plan and carry on where you left off.'],
  ['Can I change plan later?', 'Yes. You can switch plans at any time from Settings → Billing. A plan can only be chosen if it is large enough for what you already use.'],
  ['Which channels can I connect?', 'eBay, Amazon, Shopify, WooCommerce and Best Buy. How many connections you get depends on the plan.'],
]

export default function PricingPage() {
  return (
    <PublicLayout>
      <section className="mx-auto max-w-6xl px-4 pt-16">
        <div className="mx-auto mb-10 max-w-2xl text-center">
          <h1 className="text-4xl font-semibold tracking-tight text-mocha-dark">Simple plans that grow with you</h1>
          <p className="mt-3 text-slate-600">Pick by how many channels, products and teammates you have. No per-order fees.</p>
        </div>
        <PlanCards />
        <div className="mx-auto mt-20 max-w-3xl space-y-4">
          <h2 className="text-center text-2xl font-semibold text-mocha-dark">Questions</h2>
          {FAQ.map(([q, a]) => (
            <details key={q} className="rounded-xl border border-slate-200 bg-white p-4">
              <summary className="cursor-pointer font-medium">{q}</summary>
              <p className="mt-2 text-sm text-slate-600">{a}</p>
            </details>
          ))}
        </div>
      </section>
    </PublicLayout>
  )
}
