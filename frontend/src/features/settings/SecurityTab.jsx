import { useState } from 'react'
import { QRCodeSVG } from 'qrcode.react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, errorMessage } from '../../shared/api/client'
import { ErrorText, btn, btnGhost, input } from '../../shared/components/ui'

export default function SecurityTab() {
  const qc = useQueryClient()
  const me = useQuery({ queryKey: ['me'], queryFn: () => api.get('/auth/me/').then((r) => r.data) })
  const [setup, setSetup] = useState(null)
  const [code, setCode] = useState('')
  const [error, setError] = useState('')
  const done = () => { setSetup(null); setCode(''); setError(''); qc.invalidateQueries({ queryKey: ['me'] }) }
  const fail = (e) => setError(errorMessage(e))

  const start = useMutation({ mutationFn: () => api.post('/auth/2fa/setup/').then((r) => r.data), onSuccess: (d) => { setError(''); setSetup(d) }, onError: fail })
  const enable = useMutation({ mutationFn: () => api.post('/auth/2fa/enable/', { code }), onSuccess: done, onError: fail })
  const disable = useMutation({ mutationFn: () => api.post('/auth/2fa/disable/', { code }), onSuccess: done, onError: fail })

  if (!me.data) return <p className="text-sm text-slate-500">Loading…</p>
  const on = me.data.two_factor
  return (
    <div className="max-w-md space-y-3">
      <h2 className="font-semibold">Two-step login</h2>
      <p className="text-sm text-slate-600">{on ? 'On. You need a code from your authenticator app to sign in.' : 'Off. Turn it on for extra protection.'}</p>
      <ErrorText>{error}</ErrorText>
      {!on && !setup && <button className={btn} onClick={() => start.mutate()}>Set up two-step login</button>}
      {setup && (
        <div className="space-y-3">
          <p className="text-sm">Scan this with an authenticator app, then enter the 6-digit code.</p>
          <QRCodeSVG value={setup.otpauth_uri} size={160} />
          <p className="break-all text-xs text-slate-500">Or type this key: {setup.secret}</p>
          <input aria-label="Code" className={input} inputMode="numeric" placeholder="123456" value={code} onChange={(e) => setCode(e.target.value)} />
          <div className="flex gap-2">
            <button className={btn} disabled={!code} onClick={() => enable.mutate()}>Turn on</button>
            <button className={btnGhost} onClick={done}>Cancel</button>
          </div>
        </div>
      )}
      {on && (
        <div className="space-y-2">
          <input aria-label="Code" className={input} inputMode="numeric" placeholder="Current code" value={code} onChange={(e) => setCode(e.target.value)} />
          <button className={btnGhost} disabled={!code} onClick={() => disable.mutate()}>Turn off</button>
        </div>
      )}
    </div>
  )
}
