from django.urls import include, path
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenRefreshView

from apps.ai.views import GenerateView, ScoreView, TranslateView, UsageView
from apps.audit.views import ActivityViewSet
from apps.billing import staff
from apps.billing.views import (BillingView, CancelView, CheckoutView, InvoiceView, PortalView, PublicPlans, StripeWebhook,
                                 SupportAccessView)
from apps.catalog.views import JobViewSet, ProductViewSet, VariantViewSet
from apps.channels.views import (AmazonCallback, ChannelAccountViewSet, ConnectView, EbayCallback, ShopifyCallback,
                                 WooCommerceCallback)
from apps.listings.approvals import ApprovalViewSet
from apps.listings.views import ListingViewSet
from apps.notifications.views import NotificationViewSet
from apps.orders.views import OrderViewSet
from apps.pricing.views import BuyBoxView, PriceChangeViewSet, PriceImportView, PriceRuleViewSet, RepricerPauseView
from apps.reports.agency import AgencyClients
from apps.reports.views import FxRateViewSet, ProductsReport, ProfitReport, SalesReport
from apps.stock.views import StockViewSet
from apps.workspaces.views import WorkspaceViewSet
from sync.views import EbayAccountDeletion, ShopifyCompliance, ShopifyWebhook, WooCommerceWebhook

router = DefaultRouter()
router.register("workspaces", WorkspaceViewSet, basename="workspace")
router.register("channels", ChannelAccountViewSet, basename="channel")
router.register("products", ProductViewSet, basename="product")
router.register("variants", VariantViewSet, basename="variant")
router.register("jobs", JobViewSet, basename="job")
router.register("listings", ListingViewSet, basename="listing")
router.register("approvals", ApprovalViewSet, basename="approval")
router.register("orders", OrderViewSet, basename="order")
router.register("stock", StockViewSet, basename="stock")
router.register("price-rules", PriceRuleViewSet, basename="price-rule")
router.register("price-changes", PriceChangeViewSet, basename="price-change")
router.register("fx-rates", FxRateViewSet, basename="fx-rate")
router.register("notifications", NotificationViewSet, basename="notification")
router.register("activity", ActivityViewSet, basename="activity")

urlpatterns = [
    path("auth/refresh/", TokenRefreshView.as_view()),
    path("", include("apps.accounts.urls")),
    path("channels/woocommerce/callback/", WooCommerceCallback.as_view()),
    path("channels/shopify/callback/", ShopifyCallback.as_view()),
    path("channels/amazon/callback/", AmazonCallback.as_view()),
    path("channels/ebay/callback/", EbayCallback.as_view()),
    path("channels/<str:channel>/connect/", ConnectView.as_view()),
    path("ai/generate/", GenerateView.as_view()),
    path("ai/score/", ScoreView.as_view()),
    path("ai/translate/", TranslateView.as_view()),
    path("ai/usage/", UsageView.as_view()),
    path("buybox/", BuyBoxView.as_view()),
    path("reports/sales/", SalesReport.as_view()),
    path("reports/profit/", ProfitReport.as_view()),
    path("reports/products/", ProductsReport.as_view()),
    path("billing/", BillingView.as_view()),
    path("billing/cancel/", CancelView.as_view()),
    path("billing/invoices/", InvoiceView.as_view()),
    path("public/plans/", PublicPlans.as_view()),
    path("billing/checkout/", CheckoutView.as_view()),
    path("billing/portal/", PortalView.as_view()),
    path("billing/stripe/webhook/", StripeWebhook.as_view()),
    path("billing/support-access/", SupportAccessView.as_view()),
    path("admin/customers/", staff.CustomersView.as_view()),
    path("admin/failed-jobs/", staff.FailedJobsView.as_view()),
    path("admin/connections/", staff.ConnectionsView.as_view()),
    path("admin/support-grants/", staff.SupportGrantsView.as_view()),
    path("admin/invoices/<int:pk>/mark-paid/", staff.MarkPaidView.as_view()),
    path("agency/clients/", AgencyClients.as_view()),
    path("repricer/pause/", RepricerPauseView.as_view()),
    path("prices/import/", PriceImportView.as_view()),
    path("webhooks/woocommerce/<int:account_id>/", WooCommerceWebhook.as_view()),
    path("webhooks/ebay/account-deletion/", EbayAccountDeletion.as_view()),
    path("webhooks/shopify/compliance/", ShopifyCompliance.as_view()),
    path("webhooks/shopify/<int:account_id>/", ShopifyWebhook.as_view()),
    path("", include(router.urls)),
]
