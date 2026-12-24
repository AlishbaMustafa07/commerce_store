import { useEffect, useRef } from 'react'

const CLIENT_ID = import.meta.env.VITE_GOOGLE_CLIENT_ID
const SRC = 'https://accounts.google.com/gsi/client'

/** "Continue with Google". Shown only when VITE_GOOGLE_CLIENT_ID is set; the server checks the token with Google. */

export default function GoogleButton({ onToken }) {
  const box = useRef(null)
  const cb = useRef(onToken)
  useEffect(() => { cb.current = onToken })
  useEffect(() => {
    if (!CLIENT_ID) return undefined
    let cancelled = false
    const render = () => {
      if (cancelled || !box.current || !window.google?.accounts?.id) return
      window.google.accounts.id.initialize({ client_id: CLIENT_ID, callback: (r) => cb.current(r.credential) })
      window.google.accounts.id.renderButton(box.current, { theme: 'outline', size: 'large', width: 320, text: 'continue_with' })
    }
    if (window.google?.accounts?.id) render()
    else {
      let s = document.querySelector(`script[src="${SRC}"]`)
      if (!s) {
        s = document.createElement('script')
        s.src = SRC
        s.async = true
        document.head.appendChild(s)
      }
      s.addEventListener('load', render)
    }
    return () => { cancelled = true }
  }, [])
  if (!CLIENT_ID) return null
  return (
    <div className="space-y-3">
      <div ref={box} className="flex justify-center" />
      <p className="text-center text-xs uppercase tracking-wide text-slate-400">or use your email</p>
    </div>
  )
}
