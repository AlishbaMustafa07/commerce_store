import amazon from '../../assets/channels/amazon.svg'
import ebay from '../../assets/channels/ebay.svg'
import bestbuy from '../../assets/channels/bestbuy.svg'
import shopify from '../../assets/channels/shopify.svg'
import woocommerce from '../../assets/channels/woocommerce.svg'

const LOGOS = { amazon, ebay, bestbuy, shopify, woocommerce }
const NAMES = { amazon: 'Amazon', ebay: 'eBay', bestbuy: 'Best Buy', shopify: 'Shopify', woocommerce: 'WooCommerce' }

// The channel's real logo on a white tile. `size` is a Tailwind size class pair, e.g. "h-8 w-8".
export default function ChannelLogo({ channel, size = 'h-8 w-8', pad = 'p-1.5', rounded = 'rounded-lg', className = '' }) {
  return (
    <span className={`grid shrink-0 place-items-center bg-white shadow-sm ring-1 ring-black/5 ${size} ${pad} ${rounded} ${className}`}>
      <img src={LOGOS[channel]} alt="" aria-hidden="true" className="max-h-full max-w-full object-contain" title={NAMES[channel]} />
    </span>
  )
}
