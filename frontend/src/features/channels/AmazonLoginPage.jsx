import { useEffect, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api, errorMessage } from '../../shared/api/client'
import { redirect } from '../../shared/navigation'
import { ErrorText } from '../../shared/components/ui'

// Amazon sends sellers here (the app's "login URI"). We tie the seller to the workspace they are signed in to,
// then send them back to Amazon to finish approving.
export default function AmazonLoginPage() {
  const [sp] = useSearchParams()
  const [error, setError] = useState('')
  const started = useRef(false)

  useEffect(() => {
    if (started.current) return // one request only: each one makes a fresh single-use link
    started.current = true
    api.post('/channels/amazon/connect/', {
      amazon_callback_uri: sp.get('amazon_callback_uri'),
      amazon_state: sp.get('amazon_state'),
      selling_partner_id: sp.get('selling_partner_id'),
      marketplace: localStorage.getItem('amazon_marketplace') || 'US',
    }).then((r) => redirect(r.data.redirect_url)).catch((e) => setError(errorMessage(e)))
  }, [sp])

  return (
    <section className="space-y-3">
      <h1 className="text-2xl font-semibold">Connecting Amazon…</h1>
      <ErrorText>{error}</ErrorText>
      {error ? <a className="underline" href="/channels">Back to channels</a> : <p className="text-sm text-slate-500">Taking you back to Amazon to finish.</p>}
    </section>
  )
}
