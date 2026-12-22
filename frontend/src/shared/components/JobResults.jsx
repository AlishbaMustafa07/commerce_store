import { useEffect } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api, errorMessage } from '../api/client'
import { Badge, ErrorText, btnGhost } from './ui'

const FINISHED = ['done', 'failed']

// Shows a background job (jobs/{id}): progress while it runs, then one line for every item.
export default function JobResults({ jobId, title, onClose, refresh = [] }) {
  const qc = useQueryClient()
  const job = useQuery({
    queryKey: ['job', jobId],
    queryFn: () => api.get(`/jobs/${jobId}/`).then((r) => r.data),
    refetchInterval: (q) => (FINISHED.includes(q.state.data?.status) ? false : 1000),
  })
  const d = job.data
  const finished = d && FINISHED.includes(d.status)
  useEffect(() => {
    if (finished) refresh.forEach((key) => qc.invalidateQueries({ queryKey: [key] }))
  }, [finished]) // eslint-disable-line react-hooks/exhaustive-deps

  const items = d?.results ?? []
  return (
    <div className="space-y-2 rounded border border-slate-200 bg-white p-3 text-sm">
      <div className="flex items-center justify-between">
        <strong>{title}</strong>
        {onClose && <button className={btnGhost} onClick={onClose}>Close</button>}
      </div>
      <ErrorText>{job.isError ? errorMessage(job.error) : ''}</ErrorText>
      {d && !finished && (
        <div>
          <p>Working… {d.processed} of {d.total || '?'}</p>
          <progress className="w-full" max={d.total || 1} value={d.processed} />
        </div>
      )}
      {d?.status === 'failed' && <ErrorText>{d.error}</ErrorText>}
      {d?.status === 'done' && (
        <>
          <p role="status">Done: {d.succeeded} succeeded, {d.failed} failed.</p>
          <ul className="max-h-64 space-y-1 overflow-y-auto">
            {items.slice(0, 300).map((r, i) => (
              <li key={i} className="flex gap-2">
                <Badge tone={r.status === 'ok' ? 'green' : 'red'}>{r.status === 'ok' ? 'OK' : 'Failed'}</Badge>
                <span className="font-medium">{r.item}</span>
                <span className="text-slate-600">{r.message}</span>
              </li>
            ))}
            {items.length > 300 && <li>…and {items.length - 300} more.</li>}
          </ul>
        </>
      )}
    </div>
  )
}
