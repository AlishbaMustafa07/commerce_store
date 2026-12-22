import { useEffect } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api, errorMessage } from '../../shared/api/client'
import { ErrorText, btnGhost } from '../../shared/components/ui'

const FINISHED = ['done', 'failed']

export default function ImportPanel({ jobId, onClose }) {
  const qc = useQueryClient()
  const job = useQuery({
    queryKey: ['job', jobId],
    queryFn: () => api.get(`/jobs/${jobId}/`).then((r) => r.data),
    refetchInterval: (q) => (FINISHED.includes(q.state.data?.status) ? false : 1000),
  })
  const d = job.data
  const finished = d && FINISHED.includes(d.status)

  useEffect(() => {
    if (finished) qc.invalidateQueries({ queryKey: ['products'] })
  }, [finished, qc])

  const problems = (d?.results ?? []).filter((r) => r.status === 'error')
  return (
    <div className="space-y-2 rounded border border-slate-200 bg-white p-3 text-sm">
      <div className="flex items-center justify-between">
        <strong>CSV import</strong>
        <button className={btnGhost} onClick={onClose}>Close</button>
      </div>
      <ErrorText>{job.isError ? errorMessage(job.error) : ''}</ErrorText>
      {d && !finished && (
        <div>
          <p>Importing… {d.processed} of {d.total || '?'} rows</p>
          <progress className="w-full" max={d.total || 1} value={d.processed} />
        </div>
      )}
      {d?.status === 'failed' && <ErrorText>{d.error}</ErrorText>}
      {d?.status === 'done' && (
        <>
          <p>
            Done: {d.succeeded} row(s) imported, {d.failed} with errors.
          </p>
          {problems.length > 0 && (
            <ul className="max-h-48 overflow-y-auto rounded bg-red-50 p-2 text-red-800">
              {problems.slice(0, 100).map((p) => (
                <li key={p.row}>Row {p.row}{p.sku ? ` (${p.sku})` : ''}: {p.errors.join('; ')}</li>
              ))}
              {problems.length > 100 && <li>…and {problems.length - 100} more.</li>}
            </ul>
          )}
        </>
      )}
    </div>
  )
}
