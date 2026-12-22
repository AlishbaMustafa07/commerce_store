import { fireEvent, screen, waitFor } from '@testing-library/react'
import { vi } from 'vitest'
import LoginPage, { safeNext } from './LoginPage'
import { ownerAuth, renderWithApp } from '../../test-utils'
import { api } from '../../shared/api/client'

const signedOut = { ...ownerAuth, authed: false, workspace: null }

test('safeNext only allows paths inside the app', () => {
  expect(safeNext('/products')).toBe('/products')
  expect(safeNext('//evil.com')).toBe('/')
  expect(safeNext('https://evil.com')).toBe('/')
  expect(safeNext(null)).toBe('/')
})

test('asks for the two-step code, then signs in', async () => {
  const login = vi.fn()
  const post = vi.spyOn(api, 'post')
    .mockResolvedValueOnce({ data: { two_factor_required: true } })
    .mockResolvedValueOnce({ data: { access: 'a', refresh: 'r' } })
  renderWithApp(<LoginPage />, { auth: { ...signedOut, login } })

  fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'a@example.com' } })
  fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'secret-pass' } })
  fireEvent.click(screen.getByRole('button', { name: 'Sign in' }))

  const otp = await screen.findByLabelText('Two-step code')
  fireEvent.change(otp, { target: { value: '123456' } })
  fireEvent.click(screen.getByRole('button', { name: 'Verify and sign in' }))

  await waitFor(() => expect(login).toHaveBeenCalledWith({ access: 'a', refresh: 'r' }))
  expect(post).toHaveBeenLastCalledWith('/auth/login/', { email: 'a@example.com', password: 'secret-pass', otp: '123456' })
})

test('shows the server error for a wrong password', async () => {
  vi.spyOn(api, 'post').mockRejectedValue({ response: { data: { detail: 'Wrong email or password.' } } })
  renderWithApp(<LoginPage />, { auth: signedOut })
  fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'a@example.com' } })
  fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'x' } })
  fireEvent.click(screen.getByRole('button', { name: 'Sign in' }))
  expect((await screen.findByRole('alert')).textContent).toBe('Wrong email or password.')
})
