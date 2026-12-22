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
  fireEvent.click(await screen.findByRole('button', { name: 'eBay' }))
  fireEvent.change(screen.getByLabelText('eBay site'), { target: { value: 'EBAY_GB' } })
  fireEvent.click(screen.getByRole('button', { name: 'Connect eBay' }))
  await waitFor(() => expect(go).toHaveBeenCalledWith('https://auth.ebay.com/oauth2/authorize?x=1'))
  expect(post).toHaveBeenCalledWith('/channels/ebay/connect/', { marketplace: 'EBAY_GB' })

  fireEvent.click(await screen.findByRole('button', { name: 'eBay settings' }))
  fireEvent.change(await screen.findByLabelText('Shipping policy'), { target: { value: 'F1' } })
  fireEvent.change(screen.getByLabelText('Payment policy'), { target: { value: 'P1' } })
  fireEvent.change(screen.getByLabelText('Return policy'), { target: { value: 'R1' } })
  fireEvent.change(screen.getByLabelText('Item location'), { target: { value: 'loc1' } })
  fireEvent.click(screen.getByRole('button', { name: 'Save eBay settings' }))
  await waitFor(() => expect(patch).toHaveBeenCalledWith('/channels/3/configure/', {
    fulfillment_policy_id: 'F1', payment_policy_id: 'P1', return_policy_id: 'R1', merchant_location_key: 'loc1' }))
})

test('connecting Amazon sends the chosen site and remembers it for the login step', async () => {
  vi.spyOn(api, 'get').mockResolvedValue({ data: { results: [] } })
  const post = vi.spyOn(api, 'post').mockResolvedValue({ data: { authorize_url: 'https://sellercentral.amazon.co.uk/apps/authorize/consent?x=1' } })
  const go = vi.spyOn(nav, 'redirect').mockImplementation(() => {})
  renderWithApp(<ChannelsPage />)
  fireEvent.click(await screen.findByRole('button', { name: 'Amazon' }))
  fireEvent.change(screen.getByLabelText('Amazon site'), { target: { value: 'UK' } })
  fireEvent.click(screen.getByRole('button', { name: 'Connect Amazon' }))
  await waitFor(() => expect(go).toHaveBeenCalledWith('https://sellercentral.amazon.co.uk/apps/authorize/consent?x=1'))
  expect(post).toHaveBeenCalledWith('/channels/amazon/connect/', { marketplace: 'UK' })
  expect(localStorage.getItem('amazon_marketplace')).toBe('UK')
})

test('connecting Best Buy sends the address and key, then shows it as connected without leaving the page', async () => {
  vi.spyOn(api, 'get').mockResolvedValue({ data: { results: [] } })
  const post = vi.spyOn(api, 'post').mockResolvedValue({ data: { account: 5, connected: true } })
  const go = vi.spyOn(nav, 'redirect').mockImplementation(() => {})
  renderWithApp(<ChannelsPage />)
  fireEvent.click(await screen.findByRole('button', { name: 'Best Buy' }))
  fireEvent.change(screen.getByLabelText('Marketplace address'), { target: { value: 'marketplace.example.com' } })
  fireEvent.change(screen.getByLabelText('API key'), { target: { value: 'secret-key' } })
  fireEvent.click(screen.getByRole('button', { name: 'Connect Best Buy' }))
  await waitFor(() => expect(post).toHaveBeenCalledWith('/channels/bestbuy/connect/', { base_url: 'marketplace.example.com', api_key: 'secret-key' }))
  expect((await screen.findByRole('status')).textContent).toContain('Best Buy is connected')
  expect(go).not.toHaveBeenCalled()
  expect(screen.getByLabelText('API key').value).toBe('') // the key does not linger in the form
})
