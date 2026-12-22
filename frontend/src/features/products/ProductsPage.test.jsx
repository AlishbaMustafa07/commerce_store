import { fireEvent, screen, waitFor } from '@testing-library/react'
import { vi } from 'vitest'
import ProductsPage from './ProductsPage'
import { ownerAuth, renderWithApp } from '../../test-utils'
import { api } from '../../shared/api/client'

// jsdom has no layout, so give the scrolling grid a size or the virtual list draws no rows.
beforeAll(() => {
  Object.defineProperty(HTMLElement.prototype, 'clientHeight', { configurable: true, value: 520 })
  Object.defineProperty(HTMLElement.prototype, 'clientWidth', { configurable: true, value: 900 })
})

const page = {
  count: 2,
  results: [
    { id: 1, title: 'Blue Mug', brand: 'Acme', tags: ['sale'], created_at: '2026-12-01T10:00:00Z', variants: [{ sku: 'MUG-1' }] },
    { id: 2, title: 'Red Shirt', brand: 'Zed', tags: [], created_at: '2026-12-02T10:00:00Z', variants: [] },
  ],
}

test('lists products and sends the search text to the server', async () => {
  const get = vi.spyOn(api, 'get').mockResolvedValue({ data: page })
  renderWithApp(<ProductsPage />)
  expect(await screen.findByText('Blue Mug')).toBeTruthy()
  expect(screen.getByText('MUG-1')).toBeTruthy()
  expect(screen.getByText('no variants')).toBeTruthy()

  fireEvent.change(screen.getByLabelText('Search'), { target: { value: 'mug' } })
  await waitFor(() => expect(get).toHaveBeenCalledWith('/products/', { params: { q: 'mug', brand: '', tag: '', page: 1 } }))
})

test('selecting rows shows bulk actions and calls the bulk endpoint', async () => {
  vi.spyOn(api, 'get').mockResolvedValue({ data: page })
  const post = vi.spyOn(api, 'post').mockResolvedValue({ data: { affected: 1 } })
  renderWithApp(<ProductsPage />)
  fireEvent.click(await screen.findByLabelText('Select Blue Mug'))
  fireEvent.change(screen.getByLabelText('Bulk value'), { target: { value: 'summer' } })
  fireEvent.click(screen.getByRole('button', { name: 'Add tag' }))
  await waitFor(() => expect(post).toHaveBeenCalledWith('/products/bulk/', { ids: [1], action: 'add_tags', value: ['summer'] }))
})

test('a viewer can look but not edit', async () => {
  vi.spyOn(api, 'get').mockResolvedValue({ data: page })
  renderWithApp(<ProductsPage />, { auth: { ...ownerAuth, role: 'viewer', canEdit: false, canManage: false } })
  await screen.findByText('Blue Mug')
  expect(screen.queryByText('Import CSV')).toBeNull()
  expect(screen.queryByText('Add product')).toBeNull()
  expect(screen.getByLabelText('Select Blue Mug').disabled).toBe(true)
})
