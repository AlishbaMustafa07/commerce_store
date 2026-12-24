import { fireEvent, screen, waitFor } from '@testing-library/react'
import axios from 'axios'
import { vi } from 'vitest'
import App from '../../App'
import { ownerAuth, renderWithApp } from '../../test-utils'
import { api } from '../../shared/api/client'

const out = { ...ownerAuth, authed: false, workspace: null }
const PLANS = { trial_days: 14, plans: [
  { code: 'starter', name: 'Starter', price_monthly: '19.00', price_yearly: '190.00', currency: 'USD', max_channels: 2, max_skus: 500, max_users: 2, ai_requests: 100 },
  { code: 'growth', name: 'Growth', price_monthly: '49.00', price_yearly: '490.00', currency: 'USD', max_channels: 5, max_skus: 5000, max_users: 5, ai_requests: 1500 }] }

beforeEach(() => { vi.spyOn(axios, 'get').mockResolvedValue({ data: PLANS }) })

test('a visitor sees the public home page with a way to sign up, not the sign-in form', async () => {
  renderWithApp(<App />, { auth: out, route: '/' })
  expect(screen.getByRole('heading', { level: 1, name: /one place to run every sales channel/i })).toBeTruthy()
  expect(screen.getAllByRole('link', { name: 'Start free trial' })[0].getAttribute('href')).toBe('/register')
  expect(await screen.findByText('Growth')).toBeTruthy()
})

test('a signed-in user opening / lands on the dashboard, not the home page', () => {
  vi.spyOn(api, 'get').mockResolvedValue({ data: { results: [] } })
  renderWithApp(<App />, { route: '/' })
  expect(screen.getByRole('heading', { name: 'Dashboard' })).toBeTruthy()
  expect(screen.queryByText(/one place to run every sales channel/i)).toBeNull()
})

test('the pricing page shows plans from the server and switches to yearly prices', async () => {
  renderWithApp(<App />, { auth: out, route: '/pricing' })
  expect(await screen.findByText('$49.00')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Yearly' }))
  expect(screen.getByText('$490.00')).toBeTruthy()
})

test('the margin calculator recalculates profit as the numbers change', async () => {
  renderWithApp(<App />, { auth: out, route: '/tools/margin-calculator' })
  fireEvent.change(screen.getByLabelText('Selling price ($)'), { target: { value: '50' } })
  fireEvent.change(screen.getByLabelText('Item cost ($)'), { target: { value: '20' } })
  fireEvent.change(screen.getByLabelText('Shipping you pay ($)'), { target: { value: '5' } })
  fireEvent.change(screen.getByLabelText('Channel fees'), { target: { value: 'custom' } })
  fireEvent.change(screen.getByLabelText('Fee (% of price)'), { target: { value: '10' } })
  fireEvent.change(screen.getByLabelText('Fixed fee per sale ($)'), { target: { value: '0' } })
  await waitFor(() => expect(screen.getByTestId('profit').textContent).toBe('$20.00'))
  fireEvent.change(screen.getByLabelText('Item cost ($)'), { target: { value: '60' } })
  expect(screen.getByText('You lose money at this price.')).toBeTruthy()
})

test('the listing grader scores what is typed and lists the fixes', () => {
  renderWithApp(<App />, { auth: out, route: '/tools/listing-grader' })
  expect(Number(screen.getByTestId('score').textContent.split(' ')[0])).toBeLessThan(20)
  fireEvent.change(screen.getByLabelText('Title'), { target: { value: 'BEST SELLER!!! MUG' } })
  expect(screen.getByText(/Take promotional words/)).toBeTruthy()
})
