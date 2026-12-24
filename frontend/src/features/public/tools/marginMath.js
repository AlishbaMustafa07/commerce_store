// Typical selling fees. They are starting points only: sellers should enter their own rates.
export const FEE_PRESETS = [
  { id: 'custom', label: 'My own rates', percent: 0, fixed: 0 },
  { id: 'amazon', label: 'Amazon (typical referral fee)', percent: 15, fixed: 0 },
  { id: 'ebay', label: 'eBay (typical final value fee)', percent: 13, fixed: 0.3 },
  { id: 'shopify', label: 'Shopify (card processing)', percent: 2.9, fixed: 0.3 },
  { id: 'woocommerce', label: 'WooCommerce (card processing)', percent: 2.9, fixed: 0.3 },
  { id: 'bestbuy', label: 'Best Buy Marketplace (commission)', percent: 10, fixed: 0 },
]

const num = (v) => {
  const n = Number(v)
  return Number.isFinite(n) && n > 0 ? n : 0
}
const round = (n) => Math.round(n * 100) / 100

/** Profit on one sale. feePercent/adPercent are percentages of the selling price. */
export function margin({ price, cost, shipping, feePercent, fixedFee, adPercent }) {
  const p = num(price)
  const fees = round((p * num(feePercent)) / 100 + num(fixedFee))
  const ads = round((p * num(adPercent)) / 100)
  const costs = round(num(cost) + num(shipping))
  const profit = round(p - fees - ads - costs)
  return {
    fees, ads, costs, profit,
    marginPercent: p > 0 ? round((profit / p) * 100) : 0,
    markupPercent: costs > 0 ? round((profit / costs) * 100) : 0,
  }
}

/** The lowest price that still makes `targetProfit` after percentage fees. Null if the percentages leave nothing. */
export function breakEvenPrice({ cost, shipping, feePercent, fixedFee, adPercent, targetProfit = 0 }) {
  const keep = 1 - (num(feePercent) + num(adPercent)) / 100
  if (keep <= 0) return null
  return round((num(cost) + num(shipping) + num(fixedFee) + num(targetProfit)) / keep)
}
