// What each channel needs to connect, shared by the channel list and the connect (login) page.
export const KINDS = {
  woocommerce: { label: 'WooCommerce', field: 'store_url', placeholder: 'my-store.com', hint: 'Your store must use https. You will approve access on your store.' },
  shopify: { label: 'Shopify', field: 'shop', placeholder: 'my-shop.myshopify.com', hint: 'You will install the app on your shop.' },
  amazon: { label: 'Amazon', field: 'marketplace', hint: 'You will approve access in Seller Central. Items fulfilled by Amazon (FBA) are never changed by this app.' },
  bestbuy: { label: 'Best Buy', field: 'base_url', placeholder: 'marketplace.example.com', hint: 'Paste the marketplace address and an API key from your Best Buy seller portal. The key is stored encrypted and never shown again.' },
  ebay: { label: 'eBay', field: 'marketplace', hint: 'You will sign in to eBay and approve access. Listings made here cannot be edited in eBay Seller Hub, only in this app.' },
}
export const AMAZON_SITES = { US: 'United States', CA: 'Canada', MX: 'Mexico', UK: 'United Kingdom', DE: 'Germany', FR: 'France', IT: 'Italy', ES: 'Spain' }
export const EBAY_SITES = { EBAY_US: 'United States', EBAY_GB: 'United Kingdom', EBAY_DE: 'Germany', EBAY_AU: 'Australia', EBAY_CA: 'Canada', EBAY_FR: 'France', EBAY_IT: 'Italy', EBAY_ES: 'Spain' }
