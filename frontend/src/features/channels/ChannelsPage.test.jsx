import { fireEvent, screen, waitFor } from '@testing-library/react'
import { vi } from 'vitest'
import ChannelsPage from './ChannelsPage'
import { ownerAuth, renderWithApp } from '../../test-utils'
import { api } from '../../shared/api/client'
import * as nav from '../../shared/navigation'

const accounts = {
  results: [
    { id: 1, channel: 'woocommerce', name: 'shop.example.com', external_key: 'shop.example.com', status: 'connected', last_error: '', last_sync: null, settings: { buffer: 0 } },
    { id: 2, channel: 'shopify', name: 'demo.myshopify.com', external_key: 'demo.myshopify.com', status: 'needs_attention', last_error: 'The channel rejected our access. Please reconnect.', last_sync: null, settings: {} },
  ],
}

test('shows each connection with its status and the reason when it needs attention', async () => {
  vi.spyOn(api, 'get').mockResolvedValue({ data: accounts })
  renderWithApp(<ChannelsPage />)
  expect(await screen.findByText('Connected')).toBeTruthy()
  expect(screen.getByText('Needs attention')).toBeTruthy()
  expect(screen.getByText('The channel rejected our access. Please reconnect.')).toBeTruthy()
  expect(screen.getAllByText(/last sync: never/).length).toBe(2)
})

test('connecting sends the store address and goes to the approval page', async () => {
  vi.spyOn(api, 'get').mockResolvedValue({ data: { results: [] } })
  const post = vi.spyOn(api, 'post').mockResolvedValue({ data: { authorize_url: 'https://shop.example.com/wc-auth/v1/authorize?x=1' } })
  const go = vi.spyOn(nav, 'redirect').mockImplementation(() => {})
  renderWithApp(<ChannelsPage />)
  fireEvent.change(screen.getByLabelText('Store address'), { target: { value: 'shop.example.com' } })
  fireEvent.click(screen.getByRole('button', { name: 'Connect WooCommerce' }))
  await waitFor(() => expect(go).toHaveBeenCalledWith('https://shop.example.com/wc-auth/v1/authorize?x=1'))
  expect(post).toHaveBeenCalledWith('/channels/woocommerce/connect/', { store_url: 'shop.example.com' })
})

test('a server error is shown to the user', async () => {
  vi.spyOn(api, 'get').mockResolvedValue({ data: { results: [] } })
  vi.spyOn(api, 'post').mockRejectedValue({ response: { data: { store_url: ['The store address must start with https://'] } } })
  renderWithApp(<ChannelsPage />)
  fireEvent.change(screen.getByLabelText('Store address'), { target: { value: 'x' } })
  fireEvent.click(screen.getByRole('button', { name: 'Connect WooCommerce' }))
  expect((await screen.findByRole('alert')).textContent).toContain('must start with https')
})

test('reconnect re-uses the saved store address; viewers get no controls', async () => {
  vi.spyOn(api, 'get').mockResolvedValue({ data: accounts })
  const post = vi.spyOn(api, 'post').mockResolvedValue({ data: { authorize_url: 'https://demo.myshopify.com/admin/oauth/authorize' } })
  vi.spyOn(nav, 'redirect').mockImplementation(() => {})
  const { unmount } = renderWithApp(<ChannelsPage />)
  fireEvent.click(await screen.findByRole('button', { name: 'Reconnect' }))
  await waitFor(() => expect(post).toHaveBeenCalledWith('/channels/shopify/connect/', { shop: 'demo.myshopify.com' }))
  unmount()
  renderWithApp(<ChannelsPage />, { auth: { ...ownerAuth, role: 'viewer', canEdit: false, canManage: false } })
  await screen.findByText('Connected')
  expect(screen.queryByRole('button', { name: 'Reconnect' })).toBeNull()
  expect(screen.queryByText('Connect a channel')).toBeNull()
})

test('stock settings send the buffer and an empty maximum as no limit', async () => {
  vi.spyOn(api, 'get').mockResolvedValue({ data: accounts })
  const patch = vi.spyOn(api, 'patch').mockResolvedValue({ data: {} })
  renderWithApp(<ChannelsPage />)
  fireEvent.click((await screen.findAllByRole('button', { name: 'Stock settings' }))[0])
  fireEvent.change(screen.getByLabelText('Safety buffer'), { target: { value: '3' } })
  fireEvent.click(screen.getByRole('button', { name: 'Save settings' }))
  await waitFor(() => expect(patch).toHaveBeenCalledWith('/channels/1/configure/', { buffer: 3, max_shown: null }))
})
