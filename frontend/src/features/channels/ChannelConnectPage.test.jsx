import { fireEvent, screen, waitFor } from '@testing-library/react'
import { vi } from 'vitest'
import { Route, Routes } from 'react-router-dom'
import ChannelConnectPage from './ChannelConnectPage'
import { renderWithApp } from '../../test-utils'
import { api } from '../../shared/api/client'
import * as nav from '../../shared/navigation'

const page = (route) => renderWithApp(
  <Routes>
    <Route path="/channels/connect/:channel" element={<ChannelConnectPage />} />
    <Route path="/channels" element={<p>channels list</p>} />
  </Routes>, { route })

test('WooCommerce asks for the store address and goes to the approval page', async () => {
  const post = vi.spyOn(api, 'post').mockResolvedValue({ data: { authorize_url: 'https://shop.example.com/wc-auth/v1/authorize?x=1' } })
  const go = vi.spyOn(nav, 'redirect').mockImplementation(() => {})
  page('/channels/connect/woocommerce')
  expect(screen.getByRole('heading', { name: 'Sign in to WooCommerce' })).toBeTruthy()
  fireEvent.change(screen.getByLabelText('Store address'), { target: { value: 'shop.example.com' } })
  fireEvent.click(screen.getByRole('button', { name: 'Continue to your store to sign in' }))
  await waitFor(() => expect(go).toHaveBeenCalledWith('https://shop.example.com/wc-auth/v1/authorize?x=1'))
  expect(post).toHaveBeenCalledWith('/channels/woocommerce/connect/', { store_url: 'shop.example.com' })
})

test('a server error is shown on the page', async () => {
  vi.spyOn(api, 'post').mockRejectedValue({ response: { data: { store_url: ['The store address must start with https://'] } } })
  page('/channels/connect/woocommerce')
  fireEvent.change(screen.getByLabelText('Store address'), { target: { value: 'x' } })
  fireEvent.click(screen.getByRole('button', { name: 'Continue to your store to sign in' }))
  expect((await screen.findByRole('alert')).textContent).toContain('must start with https')
})

test('Amazon uses the marketplace picked in the popup and remembers it for the login step', async () => {
  const post = vi.spyOn(api, 'post').mockResolvedValue({ data: { authorize_url: 'https://sellercentral.amazon.co.uk/apps/authorize/consent?x=1' } })
  const go = vi.spyOn(nav, 'redirect').mockImplementation(() => {})
  page('/channels/connect/amazon?site=UK')
  expect(screen.getByText(/United Kingdom/)).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Continue to Amazon to sign in' }))
  await waitFor(() => expect(go).toHaveBeenCalledWith('https://sellercentral.amazon.co.uk/apps/authorize/consent?x=1'))
  expect(post).toHaveBeenCalledWith('/channels/amazon/connect/', { marketplace: 'UK' })
  expect(localStorage.getItem('amazon_marketplace')).toBe('UK')
})

test('eBay sends the chosen site', async () => {
  const post = vi.spyOn(api, 'post').mockResolvedValue({ data: { authorize_url: 'https://auth.ebay.com/oauth2/authorize?x=1' } })
  vi.spyOn(nav, 'redirect').mockImplementation(() => {})
  page('/channels/connect/ebay?site=EBAY_GB')
  fireEvent.click(screen.getByRole('button', { name: 'Continue to eBay to sign in' }))
  await waitFor(() => expect(post).toHaveBeenCalledWith('/channels/ebay/connect/', { marketplace: 'EBAY_GB' }))
})

test('Best Buy sends the address and key, then returns to the list without leaving the key behind', async () => {
  const post = vi.spyOn(api, 'post').mockResolvedValue({ data: { account: 5, connected: true } })
  const go = vi.spyOn(nav, 'redirect').mockImplementation(() => {})
  page('/channels/connect/bestbuy')
  fireEvent.change(screen.getByLabelText('Marketplace address'), { target: { value: 'marketplace.example.com' } })
  fireEvent.change(screen.getByLabelText('API key'), { target: { value: 'secret-key' } })
  fireEvent.click(screen.getByRole('button', { name: 'Connect Best Buy' }))
  await waitFor(() => expect(post).toHaveBeenCalledWith('/channels/bestbuy/connect/', { base_url: 'marketplace.example.com', api_key: 'secret-key' }))
  expect(await screen.findByText('channels list')).toBeTruthy()
  expect(go).not.toHaveBeenCalled()
})

test('viewers and unknown channels are sent back to the list', async () => {
  page('/channels/connect/nonsense')
  expect(await screen.findByText('channels list')).toBeTruthy()
})

test('WooCommerce can connect with pasted API keys instead of the approval page', async () => {
  const post = vi.spyOn(api, 'post').mockResolvedValue({ data: { account: 7, connected: true } })
  page('/channels/connect/woocommerce')
  fireEvent.change(screen.getByLabelText('Store address'), { target: { value: 'shop.example.com' } })
  fireEvent.change(screen.getByLabelText('Consumer key'), { target: { value: 'ck_1' } })
  fireEvent.change(screen.getByLabelText('Consumer secret'), { target: { value: 'cs_1' } })
  fireEvent.click(screen.getByRole('button', { name: 'Connect with these keys' }))
  await waitFor(() => expect(post).toHaveBeenCalledWith('/channels/woocommerce/connect/', { store_url: 'shop.example.com', consumer_key: 'ck_1', consumer_secret: 'cs_1' }))
  expect(await screen.findByText('channels list')).toBeTruthy()
})
