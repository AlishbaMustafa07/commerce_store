import { breakEvenPrice, margin } from './marginMath'
import { gradeListing } from './gradeListing'

test('margin takes fees, ads, cost and shipping off the price', () => {
  const r = margin({ price: 50, cost: 20, shipping: 5, feePercent: 15, fixedFee: 0.3, adPercent: 10 })
  expect(r).toMatchObject({ fees: 7.8, ads: 5, costs: 25, profit: 12.2, marginPercent: 24.4, markupPercent: 48.8 })
})

test('bad or empty numbers never produce NaN', () => {
  const r = margin({ price: '', cost: 'abc', shipping: -3, feePercent: undefined })
  expect(r.profit).toBe(0)
  expect(Number.isFinite(r.marginPercent)).toBe(true)
})

test('break-even price covers cost and percentage fees', () => {
  const price = breakEvenPrice({ cost: 20, shipping: 5, feePercent: 15, fixedFee: 0.3, adPercent: 10 })
  expect(margin({ price, cost: 20, shipping: 5, feePercent: 15, fixedFee: 0.3, adPercent: 10 }).profit).toBeGreaterThanOrEqual(0)
  expect(breakEvenPrice({ cost: 1, feePercent: 60, adPercent: 40 })).toBeNull()
})

const good = {
  channel: 'amazon', title: 'Acme Ceramic Coffee Mug, 350 ml, Dishwasher Safe, White', brand: 'Acme', barcode: '012345678905', images: 7,
  bullets: ['Holds 350 ml of your favourite drink', 'Dishwasher and microwave safe glaze', 'Comfortable handle for a secure grip', 'Smooth finish that is easy to clean', 'Gift-ready in a plain cardboard box'].join('\n'),
  description: 'A sturdy ceramic mug made for daily use. '.repeat(5),
}

test('a complete listing scores strongly and an empty one weakly', () => {
  expect(gradeListing(good)).toMatchObject({ score: 100, grade: 'Strong' })
  const empty = gradeListing({ channel: 'amazon' })
  expect(empty.score).toBeLessThan(20)
  expect(empty.grade).toBe('Weak')
})

test('each problem is named with a fix', () => {
  const r = gradeListing({ ...good, title: 'BEST SELLER!!! MUG', images: 2, barcode: '12' })
  const failed = r.checks.filter((c) => !c.pass).map((c) => c.id)
  expect(failed).toEqual(expect.arrayContaining(['title-present', 'title-caps', 'title-promo', 'images', 'barcode']))
  expect(r.checks.find((c) => c.id === 'barcode').text).toMatch(/UPC\/EAN/)
})

test('eBay has a shorter title limit and no bullet checks', () => {
  const long = 'x'.repeat(90) + ' mug'
  const r = gradeListing({ ...good, channel: 'ebay', title: long })
  expect(r.checks.find((c) => c.id === 'title-max').pass).toBe(false)
  expect(r.checks.some((c) => c.group === 'Bullet points')).toBe(false)
})
