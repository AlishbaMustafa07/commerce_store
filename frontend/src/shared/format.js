export const when = (iso) => (iso ? new Date(iso).toLocaleString() : 'never')
export const money = (amount, currency = 'USD') =>
  new Intl.NumberFormat(undefined, { style: 'currency', currency }).format(Number(amount))
