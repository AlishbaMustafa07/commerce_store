// Screen registry: the sidebar and the routes inside the app are generated from this list.
import DashboardPage from './features/dashboard/DashboardPage'
import ChannelsPage from './features/channels/ChannelsPage'
import ProductsPage from './features/products/ProductsPage'
import ListingsPage from './features/listings/ListingsPage'
import BulkPage from './features/bulk/BulkPage'
import StockPage from './features/stock/StockPage'
import PricingPage from './features/pricing/PricingPage'
import OrdersPage from './features/orders/OrdersPage'
import TrueMarginPage from './features/margin/TrueMarginPage'
import HelpPage from './features/help/HelpPage'
import ReportsPage from './features/reports/ReportsPage'
import ApprovalsPage from './features/approvals/ApprovalsPage'
import AgencyPage from './features/agency/AgencyPage'
import ActivityPage from './features/activity/ActivityPage'
import SettingsPage from './features/settings/SettingsPage'
import AdminPage from './features/admin/AdminPage'

export const SCREENS = [
  { path: '/', title: 'Dashboard', Component: DashboardPage },
  { path: '/channels', title: 'Channels', Component: ChannelsPage },
  { path: '/products', title: 'Products', Component: ProductsPage },
  { path: '/listings', title: 'Listing editor', Component: ListingsPage },
  { path: '/bulk', title: 'Bulk actions', Component: BulkPage },
  { path: '/stock', title: 'Stock', Component: StockPage },
  { path: '/price-rules', title: 'Pricing', Component: PricingPage },
  { path: '/orders', title: 'Orders', Component: OrdersPage },
  { path: '/true-margin', title: 'True Margin', Component: TrueMarginPage },
  { path: '/reports', title: 'Reports', Component: ReportsPage },
  { path: '/approvals', title: 'Approvals', Component: ApprovalsPage },
  { path: '/agency', title: 'Agency board', Component: AgencyPage },
  { path: '/activity', title: 'Activity', Component: ActivityPage },
  { path: '/settings', title: 'Settings', Component: SettingsPage },
  { path: '/help', title: 'Help Center', Component: HelpPage },
  { path: '/admin', title: 'Super admin', Component: AdminPage, staff: true },
]
