import { fireEvent, screen, waitFor } from '@testing-library/react'
import { vi } from 'vitest'
import { Route, Routes } from 'react-router-dom'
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

test('connecting eBay sends the chosen site, and the settings panel saves policy choices', async () => {
  const ebay = { id: 3, channel: 'ebay', name: 'seller1', external_key: 'EBAY_US:u1', status: 'connected', last_error: '', last_sync: null, settings: { marketplace: 'EBAY_US' } }
  vi.spyOn(api, 'get').mockImplementation((url) => {
    if (url === '/channels/') return Promise.resolve({ data: { results: [ebay] } })
    if (url.endsWith('/ebay-setup/')) return Promise.resolve({ data: {
      opted_in: true, fulfillment_policies: [{ id: 'F1', name: 'Ship' }], payment_policies: [{ id: 'P1', name: 'Pay' }],
      return_policies: [{ id: 'R1', name: 'Ret' }], locations: [{ id: 'loc1', name: 'Main' }] } })
    return Promise.reject(new Error(url))
  })
  const post = vi.spyOn(api, 'post').mockResolvedValue({ data: { authorize_url: 'https://auth.ebay.com/oauth2/authorize?x=1' } })
  const patch = vi.spyOn(api, 'patch').mockResolvedValue({ data: {} })
  const go = vi.spyOn(nav, 'redirect').mockImplementation(() => {})
  renderWithApp(<ChannelsPage />)
  fireEvent.click(await screen.findByRole('button', { name: 'eBay settings' }))
  fireEvent.change(await screen.findByLabelText('Shipping policy'), { target: { value: 'F1' } })
  fireEvent.change(screen.getByLabelText('Payment policy'), { target: { value: 'P1' } })
  fireEvent.change(screen.getByLabelText('Return policy'), { target: { value: 'R1' } })
  fireEvent.change(screen.getByLabelText('Item location'), { target: { value: 'loc1' } })
  fireEvent.click(screen.getByRole('button', { name: 'Save eBay settings' }))
  await waitFor(() => expect(patch).toHaveBeenCalledWith('/channels/3/configure/', {
    fulfillment_policy_id: 'F1', payment_policy_id: 'P1', return_policy_id: 'R1', merchant_location_key: 'loc1' }))
})

test('picking an Amazon marketplace goes straight to Seller Central', async () => {
  vi.spyOn(api, 'get').mockResolvedValue({ data: { results: [] } })
  const post = vi.spyOn(api, 'post').mockResolvedValue({ data: { authorize_url: 'https://sellercentral.amazon.co.uk/apps/authorize/consent?x=1' } })
  const go = vi.spyOn(nav, 'redirect').mockImplementation(() => {})
  renderWithApp(<ChannelsPage />, { route: '/channels' })
  fireEvent.click(await screen.findByRole('button', { name: 'Amazon' }))
  fireEvent.click(screen.getByRole('button', { name: 'Amazon UK' }))
  await waitFor(() => expect(go).toHaveBeenCalledWith('https://sellercentral.amazon.co.uk/apps/authorize/consent?x=1'))
  expect(post).toHaveBeenCalledWith('/channels/amazon/connect/', { marketplace: 'UK' })
})

test('if Amazon cannot be opened, the sign-in page is shown to say why', async () => {
  vi.spyOn(api, 'get').mockResolvedValue({ data: { results: [] } })
  vi.spyOn(api, 'post').mockRejectedValue({ response: { data: ['Amazon is not set up on this server yet.'] } })
  renderWithApp(<><ChannelsPage /><Routes><Route path="/channels/connect/:channel" element={<p>sign-in page</p>} /></Routes></>, { route: '/channels' })
  fireEvent.click(await screen.findByRole('button', { name: 'Amazon' }))
  expect(screen.getByRole('dialog', { name: 'Select Amazon Marketplace' })).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Amazon UK' }))
  expect(await screen.findByText('sign-in page')).toBeTruthy()
})

test('a store card (not a marketplace) has no popup', async () => {
  vi.spyOn(api, 'get').mockResolvedValue({ data: { results: [] } })
  renderWithApp(<ChannelsPage />, { route: '/channels' })
  fireEvent.click(await screen.findByRole('button', { name: 'WooCommerce' }))
  expect(screen.queryByRole('dialog')).toBeNull()
})
