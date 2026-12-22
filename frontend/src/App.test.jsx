import { screen } from '@testing-library/react'
import App from './App'
import { ownerAuth, renderWithApp } from './test-utils'

test('a signed-out visitor is sent to the sign-in page', () => {
  renderWithApp(<App />, { auth: { ...ownerAuth, authed: false, workspace: null }, route: '/products' })
  expect(screen.getByRole('heading', { name: 'Sign in' })).toBeTruthy()
})

test('a signed-in user sees the app with the workspace name', () => {
  renderWithApp(<App />)
  expect(screen.getByRole('heading', { name: 'Dashboard' })).toBeTruthy()
  expect(screen.getByRole('option', { name: 'My workspace' })).toBeTruthy()
})
