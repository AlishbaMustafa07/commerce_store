import { Route, Routes } from 'react-router-dom'
import Layout from './shared/components/Layout'
import RequireAuth from './shared/auth/RequireAuth'
import { SCREENS } from './screens'
import LoginPage from './features/auth/LoginPage'
import RegisterPage from './features/auth/RegisterPage'
import VerifyEmailPage from './features/auth/VerifyEmailPage'
import ResetPasswordPage from './features/auth/ResetPasswordPage'
import AmazonLoginPage from './features/channels/AmazonLoginPage'
import AcceptInvitePage from './features/auth/AcceptInvitePage'

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/register" element={<RegisterPage />} />
      <Route path="/verify-email" element={<VerifyEmailPage />} />
      <Route path="/reset-password" element={<ResetPasswordPage />} />
      <Route path="/accept-invite" element={<AcceptInvitePage />} />
      <Route
        element={
          <RequireAuth>
            <Layout />
          </RequireAuth>
        }
      >
        <Route path="/amazon/login" element={<AmazonLoginPage />} />
        {SCREENS.map(({ path, Component }) => (
          <Route key={path} path={path} element={<Component />} />
        ))}
      </Route>
    </Routes>
  )
}
