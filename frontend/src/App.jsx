import { Route, Routes } from 'react-router-dom'
import Layout from './shared/components/Layout'
import RequireAuth from './shared/auth/RequireAuth'
import { SCREENS } from './screens'
import LoginPage from './features/auth/LoginPage'
import RegisterPage from './features/auth/RegisterPage'
import VerifyEmailPage from './features/auth/VerifyEmailPage'
import ResetPasswordPage from './features/auth/ResetPasswordPage'
import AmazonLoginPage from './features/channels/AmazonLoginPage'
import ChannelConnectPage from './features/channels/ChannelConnectPage'
import AcceptInvitePage from './features/auth/AcceptInvitePage'
import { useAuth } from './shared/auth/AuthContext'
import LandingPage from './features/public/LandingPage'
import PricingPage from './features/public/PricingPage'
import ToolsPage from './features/public/ToolsPage'
import MarginCalculatorPage from './features/public/tools/MarginCalculatorPage'
import ListingGraderPage from './features/public/tools/ListingGraderPage'
import DashboardPage from './features/dashboard/DashboardPage'
import TrueMarginPage from './features/margin/TrueMarginPage'

// Visitors see the public home page; signed-in users go straight to their dashboard.
function Home() {
  const { authed } = useAuth()
  if (!authed) return <LandingPage />
  return (
    <RequireAuth>
      <Layout>
        <DashboardPage />
      </Layout>
    </RequireAuth>
  )
}

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<Home />} />
      <Route path="/pricing" element={<PricingPage />} />
      <Route path="/tools" element={<ToolsPage />} />
      <Route path="/tools/margin-calculator" element={<MarginCalculatorPage />} />
      <Route path="/tools/listing-grader" element={<ListingGraderPage />} />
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
        <Route path="/true-margin/:tab" element={<TrueMarginPage />} />
        <Route path="/amazon/login" element={<AmazonLoginPage />} />
        <Route path="/channels/connect/:channel" element={<ChannelConnectPage />} />
        {SCREENS.filter((s) => s.path !== '/').map(({ path, Component }) => (
          <Route key={path} path={path} element={<Component />} />
        ))}
      </Route>
    </Routes>
  )
}
