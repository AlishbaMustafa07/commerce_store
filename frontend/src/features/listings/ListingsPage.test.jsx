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
  expect(screen.queryByRole('button', { name: 'New eBay listing' })).toBeNull()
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
  fireEvent.click(await screen.findByRole('button', { name: 'New eBay listing' }))
  await screen.findByRole('option', { name: 'seller1' })
  fireEvent.change(screen.getByLabelText('eBay account'), { target: { value: '2' } })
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
