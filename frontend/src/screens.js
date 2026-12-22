// Screen registry: sidebar and routes are generated from this list.
import LoginPage from './features/login/LoginPage'
import DashboardPage from './features/dashboard/DashboardPage'
import ChannelsPage from './features/channels/ChannelsPage'
import ProductsPage from './features/products/ProductsPage'
import ListingsPage from './features/listings/ListingsPage'
import BulkPage from './features/bulk/BulkPage'
import StockPage from './features/stock/StockPage'
import PricingPage from './features/pricing/PricingPage'
import OrdersPage from './features/orders/OrdersPage'
import ReportsPage from './features/reports/ReportsPage'
import ApprovalsPage from './features/approvals/ApprovalsPage'
import AgencyPage from './features/agency/AgencyPage'
import SettingsPage from './features/settings/SettingsPage'
import AdminPage from './features/admin/AdminPage'

export const SCREENS = [
  { path: '/login', title: 'Login', Component: LoginPage },
  { path: '/', title: 'Dashboard', Component: DashboardPage },
  { path: '/channels', title: 'Channels', Component: ChannelsPage },
  { path: '/products', title: 'Products', Component: ProductsPage },
  { path: '/listings', title: 'Listing editor', Component: ListingsPage },
  { path: '/bulk', title: 'Bulk actions', Component: BulkPage },
  { path: '/stock', title: 'Stock', Component: StockPage },
  { path: '/pricing', title: 'Pricing', Component: PricingPage },
  { path: '/orders', title: 'Orders', Component: OrdersPage },
  { path: '/reports', title: 'Reports', Component: ReportsPage },
  { path: '/approvals', title: 'Approvals', Component: ApprovalsPage },
  { path: '/agency', title: 'Agency board', Component: AgencyPage },
  { path: '/settings', title: 'Settings', Component: SettingsPage },
  { path: '/admin', title: 'Super admin', Component: AdminPage },
]
