import { fireEvent, screen, waitFor } from '@testing-library/react'
import { vi } from 'vitest'
import ListingsPage from './ListingsPage'
import { ownerAuth, renderWithApp } from '../../test-utils'
import { api } from '../../shared/api/client'

const listing = (over = {}) => ({
  id: 1, product: 5, channel_account: 2, channel: 'ebay', status: 'draft', errors: [], created_at: '', price: null,
  content: { title: 'Blue mug' }, variants: [{ id: 1, variant: 9, sku: 'A1', options: {}, price: '10.00' }], ...over,
})

test('shows status and eBay error messages on a listing', async () => {
  vi.spyOn(api, 'get').mockResolvedValue({ data: { results: [listing({ status: 'error', errors: ['The condition is not valid.'] })] } })
  renderWithApp(<ListingsPage />)
  expect(await screen.findByText('Blue mug')).toBeTruthy()
  expect(screen.getByText('Error')).toBeTruthy()
  expect(screen.getByText('The condition is not valid.')).toBeTruthy()
})

test('check lists every problem; publish shows problems the server refuses with', async () => {
  vi.spyOn(api, 'get').mockResolvedValue({ data: { results: [listing()] } })
  const post = vi.spyOn(api, 'post')
    .mockResolvedValueOnce({ data: { ok: false, problems: ['Choose an eBay category.', 'Add at least one image.'] } })
    .mockRejectedValueOnce({ response: { data: { problems: ['Choose a payment policy in the eBay settings.'] } } })
  renderWithApp(<ListingsPage />)
  fireEvent.click(await screen.findByRole('button', { name: 'Check' }))
  expect(await screen.findByText('Add at least one image.')).toBeTruthy()
  expect(post).toHaveBeenCalledWith('/listings/1/validate/')
  fireEvent.click(screen.getByRole('button', { name: 'Publish' }))
  expect(await screen.findByText('Choose a payment policy in the eBay settings.')).toBeTruthy()
})

test('a live listing can be ended after confirming; viewers get no buttons', async () => {
  vi.spyOn(api, 'get').mockResolvedValue({ data: { results: [listing({ status: 'live', content: { title: 'Blue mug', ebay_listing_id: '123' } })] } })
  const post = vi.spyOn(api, 'post').mockResolvedValue({ data: {} })
  vi.spyOn(window, 'confirm').mockReturnValue(true)
  const { unmount } = renderWithApp(<ListingsPage />)
  expect(await screen.findByText(/eBay item 123/)).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'End listing' }))
  await waitFor(() => expect(post).toHaveBeenCalledWith('/listings/1/end/'))
  unmount()
  renderWithApp(<ListingsPage />, { auth: { ...ownerAuth, canEdit: false, role: 'viewer' } })
  await screen.findByText('Blue mug')
  expect(screen.queryByRole('button', { name: 'End listing' })).toBeNull()
  expect(screen.queryByRole('button', { name: 'New listing' })).toBeNull()
})

test('creating a listing sends the chosen category, specifics and prices', async () => {
  const product = { id: 5, title: 'Blue mug', description: 'Nice', variants: [{ id: 9, sku: 'A1', options: {} }] }
  vi.spyOn(api, 'get').mockImplementation((url) => {
    if (url === '/listings/') return Promise.resolve({ data: { results: [] } })
    if (url === '/channels/') return Promise.resolve({ data: { results: [{ id: 2, channel: 'ebay', status: 'connected', name: 'seller1', external_key: 'EBAY_US:u1' }] } })
    if (url === '/products/') return Promise.resolve({ data: { results: [product] } })
    if (url.endsWith('/ebay-categories/')) return Promise.resolve({ data: [{ id: '20625', name: 'Mugs', path: 'Home > Kitchen' }] })
    if (url.endsWith('/ebay-aspects/')) return Promise.resolve({ data: [{ name: 'Brand', required: true, values: [] }] })
    return Promise.reject(new Error(url))
  })
  const post = vi.spyOn(api, 'post').mockResolvedValue({ data: {} })
  renderWithApp(<ListingsPage />)
  fireEvent.click(await screen.findByRole('button', { name: 'New listing' }))
  await screen.findByRole('option', { name: 'eBay · seller1' })
  fireEvent.change(screen.getByLabelText('Channel account'), { target: { value: '2' } })
  await screen.findByRole('option', { name: 'Blue mug' })
  fireEvent.change(screen.getByLabelText('Product'), { target: { value: '5' } })
  fireEvent.change(screen.getByLabelText('eBay category'), { target: { value: 'mug' } })
  fireEvent.click(await screen.findByRole('button', { name: 'Mugs' }))
  fireEvent.change(await screen.findByLabelText('Brand'), { target: { value: 'Acme' } })
  fireEvent.change(screen.getByLabelText('Price A1'), { target: { value: '12.50' } })
  fireEvent.click(screen.getByRole('button', { name: 'Save draft' }))
  await waitFor(() => expect(post).toHaveBeenCalled())
  expect(post).toHaveBeenCalledWith('/listings/', {
    product: 5, channel_account: 2,
    content: { title: 'Blue mug', description: 'Nice', category_id: '20625', condition: 'NEW', aspects: { Brand: ['Acme'] } },
    variants: [{ variant: 9, price: '12.50' }],
  })
})

test('an Amazon listing asks for the product type and the details Amazon requires', async () => {
  const product = { id: 5, title: 'Blue mug', description: 'Nice', brand: 'Acme', variants: [{ id: 9, sku: 'A1', options: {} }] }
  vi.spyOn(api, 'get').mockImplementation((url) => {
    if (url === '/listings/') return Promise.resolve({ data: { results: [] } })
    if (url === '/channels/') return Promise.resolve({ data: { results: [{ id: 4, channel: 'amazon', status: 'connected', name: 'Amazon US', external_key: 'US:A1' }] } })
    if (url === '/products/') return Promise.resolve({ data: { results: [product] } })
    if (url.endsWith('/amazon-product-types/')) return Promise.resolve({ data: [{ name: 'MUG', display_name: 'Mug' }] })
    if (url.endsWith('/amazon-attributes/')) return Promise.resolve({ data: [
      { name: 'item_name', title: 'Item Name', required: true, managed: true },
      { name: 'color', title: 'Colour', required: true, managed: false }] })
    return Promise.reject(new Error(url))
  })
  const post = vi.spyOn(api, 'post').mockResolvedValue({ data: {} })
  renderWithApp(<ListingsPage />)
  fireEvent.click(await screen.findByRole('button', { name: 'New listing' }))
  await screen.findByRole('option', { name: 'Amazon · Amazon US' })
  fireEvent.change(screen.getByLabelText('Channel account'), { target: { value: '4' } })
  await screen.findByRole('option', { name: 'Blue mug' })
  fireEvent.change(screen.getByLabelText('Product'), { target: { value: '5' } })
  fireEvent.change(screen.getByLabelText('Amazon product type'), { target: { value: 'mug' } })
  fireEvent.click(await screen.findByRole('button', { name: 'Mug' }))
  fireEvent.change(await screen.findByLabelText('Colour'), { target: { value: 'Blue' } })
  expect(screen.queryByLabelText('Item Name')).toBeNull() // filled in by the platform, not asked
  fireEvent.change(screen.getByLabelText('Bullet points (one per line, up to 5)'), { target: { value: 'Holds coffee\n\nDishwasher safe' } })
  fireEvent.change(screen.getByLabelText('Price A1'), { target: { value: '9.50' } })
  fireEvent.click(screen.getByRole('button', { name: 'Save draft' }))
  await waitFor(() => expect(post).toHaveBeenCalled())
  expect(post).toHaveBeenCalledWith('/listings/', {
    product: 5, channel_account: 4,
    content: { title: 'Blue mug', description: 'Nice', product_type: 'MUG', brand: 'Acme', bullets: ['Holds coffee', 'Dishwasher safe'], attributes: { color: 'Blue' } },
    variants: [{ variant: 9, price: '9.50' }],
  })
})

test('a Best Buy listing needs only prices; the product ID is optional', async () => {
  const product = { id: 5, title: 'Blue mug', description: 'Nice', variants: [{ id: 9, sku: 'A1', options: {} }] }
  vi.spyOn(api, 'get').mockImplementation((url) => {
    if (url === '/listings/') return Promise.resolve({ data: { results: [] } })
    if (url === '/channels/') return Promise.resolve({ data: { results: [{ id: 6, channel: 'bestbuy', status: 'connected', name: 'Best Buy · Shop', external_key: 'm.example.com' }] } })
    if (url === '/products/') return Promise.resolve({ data: { results: [product] } })
    return Promise.reject(new Error(url))
  })
  const post = vi.spyOn(api, 'post').mockResolvedValue({ data: {} })
  renderWithApp(<ListingsPage />)
  fireEvent.click(await screen.findByRole('button', { name: 'New listing' }))
  await screen.findByRole('option', { name: 'Best Buy · Best Buy · Shop' })
  fireEvent.change(screen.getByLabelText('Channel account'), { target: { value: '6' } })
  await screen.findByRole('option', { name: 'Blue mug' })
  fireEvent.change(screen.getByLabelText('Product'), { target: { value: '5' } })
  expect(screen.queryByLabelText('Description')).toBeNull()
  fireEvent.change(screen.getByLabelText('Price A1'), { target: { value: '19.99' } })
  fireEvent.click(screen.getByRole('button', { name: 'Save draft' }))
  await waitFor(() => expect(post).toHaveBeenCalled())
  expect(post).toHaveBeenCalledWith('/listings/', { product: 5, channel_account: 6, content: { title: 'Blue mug' }, variants: [{ variant: 9, price: '19.99' }] })
})
