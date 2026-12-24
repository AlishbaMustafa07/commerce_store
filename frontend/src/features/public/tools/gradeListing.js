// A quick, rule-based check of a listing's text and basics. It does not predict ranking or sales.
export const CHANNELS = {
  amazon: { label: 'Amazon', titleMax: 200, bullets: 5, images: 7 },
  ebay: { label: 'eBay', titleMax: 80, bullets: 0, images: 8 },
  other: { label: 'Any other channel', titleMax: 150, bullets: 0, images: 5 },
}
const PROMO = /\b(free shipping|best seller|bestseller|best price|cheap|sale|hot|100% ?(guaranteed|authentic)|l@@k)\b/i

export function gradeListing({ channel = 'amazon', title = '', bullets = '', description = '', images = 0, brand = '', barcode = '' }) {
  const rule = CHANNELS[channel] ?? CHANNELS.other
  const t = title.trim()
  const bl = bullets.split('\n').map((b) => b.trim()).filter(Boolean)
  const d = description.trim()
  const checks = []
  const add = (id, group, points, pass, good, fix) => checks.push({ id, group, points, pass, text: pass ? good : fix })

  add('title-present', 'Title', 10, t.length >= 30, 'The title is long enough to say what the product is.', 'Make the title longer (at least 30 characters): brand, product type, key feature, size or colour.')
  add('title-max', 'Title', 10, t.length > 0 && t.length <= rule.titleMax, `The title fits ${rule.label}'s ${rule.titleMax}-character limit.`, `Shorten the title to ${rule.titleMax} characters or fewer${t.length ? ` (it is ${t.length})` : ''}.`)
  add('title-caps', 'Title', 5, t.length > 0 && t !== t.toUpperCase(), 'The title is not written in capitals.', 'Do not write the whole title in capitals.')
  add('title-promo', 'Title', 10, t.length > 0 && !PROMO.test(t) && !/[!$]{2,}/.test(t), 'The title has no promotional phrases.', 'Take promotional words ("free shipping", "best seller", "sale") and repeated ! or $ out of the title.')
  if (rule.bullets) {
    add('bullets-count', 'Bullet points', 10, bl.length >= rule.bullets, `There are ${rule.bullets} or more bullet points.`, `Write ${rule.bullets} bullet points (you have ${bl.length}).`)
    add('bullets-length', 'Bullet points', 10, bl.length > 0 && bl.every((b) => b.length >= 25 && b.length <= 300), 'Each bullet point is a useful length.', 'Make each bullet point between 25 and 300 characters: one benefit or fact each.')
  }
  add('description', 'Description', 15, d.length >= 150, 'The description gives buyers enough detail.', `Write a description of at least 150 characters${d ? ` (it is ${d.length})` : ''}.`)
  add('images', 'Pictures', 15, num(images) >= rule.images, `There are ${rule.images} or more pictures.`, `Add more pictures: aim for ${rule.images} or more (you have ${num(images)}).`)
  add('brand', 'Details', 5, brand.trim().length > 0, 'The brand is filled in.', 'Fill in the brand.')
  add('barcode', 'Details', 10, /^\d{8}$|^\d{12,14}$/.test(barcode.trim()), 'A barcode (UPC/EAN) is filled in.', 'Add the UPC/EAN barcode (8, 12, 13 or 14 digits).')

  const total = checks.reduce((s, c) => s + c.points, 0)
  const earned = checks.reduce((s, c) => s + (c.pass ? c.points : 0), 0)
  const score = Math.round((earned / total) * 100)
  return { score, grade: score >= 85 ? 'Strong' : score >= 60 ? 'Needs work' : 'Weak', checks }
}

function num(v) {
  const n = Number(v)
  return Number.isFinite(n) && n > 0 ? Math.floor(n) : 0
}
