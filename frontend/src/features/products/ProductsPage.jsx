import { useEffect, useMemo, useRef, useState } from 'react'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { flexRender, getCoreRowModel, useReactTable } from '@tanstack/react-table'
import { useVirtualizer } from '@tanstack/react-virtual'
import { api, errorMessage } from '../../shared/api/client'
import { useAuth } from '../../shared/auth/AuthContext'
import { ErrorText, btn, btnDanger, btnGhost, input } from '../../shared/components/ui'
import ImportPanel from './ImportPanel'
import NewProductForm from './NewProductForm'

const GRID = '36px minmax(180px,2fr) minmax(100px,1fr) minmax(140px,1.5fr) minmax(120px,1.5fr) 110px'
const ROW_HEIGHT = 44

export default function ProductsPage() {
  const { workspace, canEdit } = useAuth()
  const qc = useQueryClient()
  const [page, setPage] = useState(1)
  const [search, setSearch] = useState('')
  const [q, setQ] = useState('')
  const [brand, setBrand] = useState('')
  const [tag, setTag] = useState('')
  const [selected, setSelected] = useState(() => new Set())
  const [bulkValue, setBulkValue] = useState('')
  const [message, setMessage] = useState('')
  const [showNew, setShowNew] = useState(false)
  const [importJobId, setImportJobId] = useState(null)
  const fileRef = useRef(null)

  useEffect(() => {
    const t = setTimeout(() => setQ(search), 300)
    return () => clearTimeout(t)
  }, [search])
  useEffect(() => {
    setPage(1)
    setSelected(new Set())
  }, [q, brand, tag])

  const params = useMemo(() => ({ q, brand, tag }), [q, brand, tag])
  const products = useQuery({
    queryKey: ['products', workspace.id, page, params],
    queryFn: () => api.get('/products/', { params: { ...params, page } }).then((r) => r.data),
    placeholderData: keepPreviousData,
  })
  const rows = products.data?.results ?? []
  const count = products.data?.count ?? 0
  const pageCount = Math.max(1, Math.ceil(count / 50))

  const columns = useMemo(
    () => [
      { id: 'title', header: 'Title', cell: ({ row }) => <span className="font-medium">{row.original.title}</span> },
      { id: 'brand', header: 'Brand', cell: ({ row }) => row.original.brand },
      {
        id: 'skus',
        header: 'SKUs',
        cell: ({ row }) => {
          const v = row.original.variants
          if (!v.length) return <span className="text-slate-400">no variants</span>
          return `${v.slice(0, 2).map((x) => x.sku).join(', ')}${v.length > 2 ? ` +${v.length - 2}` : ''}`
        },
      },
      {
        id: 'tags',
        header: 'Tags',
        cell: ({ row }) =>
          row.original.tags.map((t) => (
            <span key={t} className="mr-1 rounded bg-slate-100 px-1.5 py-0.5 text-xs">{t}</span>
          )),
      },
      { id: 'created', header: 'Added', cell: ({ row }) => row.original.created_at.slice(0, 10) },
    ],
    [],
  )
  const table = useReactTable({ data: rows, columns, getCoreRowModel: getCoreRowModel(), getRowId: (r) => String(r.id) })
  const tableRows = table.getRowModel().rows

  // Only the rows on screen are drawn, so a long list stays fast.
  const scrollRef = useRef(null)
  const virt = useVirtualizer({
    count: tableRows.length,
    getScrollElement: () => scrollRef.current,
    estimateSize: () => ROW_HEIGHT,
    overscan: 8,
  })

  const allSelected = rows.length > 0 && rows.every((r) => selected.has(r.id))
  const toggle = (id) =>
    setSelected((s) => {
      const n = new Set(s)
      if (n.has(id)) n.delete(id)
      else n.add(id)
      return n
    })
  const toggleAll = () => setSelected(allSelected ? new Set() : new Set(rows.map((r) => r.id)))

  const bulk = useMutation({
    mutationFn: ({ action, value }) =>
      api.post('/products/bulk/', { ids: [...selected], action, value }).then((r) => r.data),
    onSuccess: (d, v) => {
      setMessage(`${d.affected} product(s) updated.`)
      setBulkValue('')
      if (v.action === 'delete') setSelected(new Set())
      qc.invalidateQueries({ queryKey: ['products'] })
    },
    onError: (e) => setMessage(errorMessage(e)),
  })
  const runBulk = (action, needsValue) => {
    const value = bulkValue.trim()
    if (needsValue && !value) return setMessage('Type a value first.')
    if (action === 'delete' && !window.confirm(`Delete ${selected.size} product(s)? This cannot be undone.`)) return
    const v = action === 'set_brand' ? value : action === 'delete' ? undefined : [value]
    bulk.mutate({ action, value: v })
  }

  const exportCsv = async () => {
    try {
      const r = await api.get('/products/export/', { params, responseType: 'blob' })
      const url = URL.createObjectURL(r.data)
      const a = document.createElement('a')
      a.href = url
      a.download = 'products.csv'
      a.click()
      URL.revokeObjectURL(url)
    } catch (e) {
      setMessage(errorMessage(e))
    }
  }

  const upload = useMutation({
    mutationFn: (file) => {
      const fd = new FormData()
      fd.append('file', file)
      return api.post('/products/import/', fd).then((r) => r.data)
    },
    onSuccess: (d) => setImportJobId(d.job_id),
    onError: (e) => setMessage(errorMessage(e)),
  })

  return (
    <section className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <h1 className="mr-auto text-2xl font-semibold">Products</h1>
        <input aria-label="Search" className={`${input} !w-56`} placeholder="Search title, SKU, GTIN" value={search} onChange={(e) => setSearch(e.target.value)} />
        <input aria-label="Brand filter" className={`${input} !w-32`} placeholder="Brand" value={brand} onChange={(e) => setBrand(e.target.value)} />
        <input aria-label="Tag filter" className={`${input} !w-32`} placeholder="Tag" value={tag} onChange={(e) => setTag(e.target.value)} />
        <button className={btnGhost} onClick={exportCsv}>Export CSV</button>
        {canEdit && (
          <>
            <input ref={fileRef} type="file" accept=".csv,text/csv" hidden data-testid="csv-file"
              onChange={(e) => { const f = e.target.files[0]; e.target.value = ''; if (f) upload.mutate(f) }} />
            <button className={btnGhost} disabled={upload.isPending} onClick={() => fileRef.current.click()}>Import CSV</button>
            <button className={btn} onClick={() => setShowNew((s) => !s)}>Add product</button>
          </>
        )}
      </div>

      {showNew && canEdit && <NewProductForm onDone={() => setShowNew(false)} />}
      {importJobId && <ImportPanel jobId={importJobId} onClose={() => setImportJobId(null)} />}
      <ErrorText>{products.isError ? errorMessage(products.error) : ''}</ErrorText>
      {message && <p role="status" className="text-sm text-slate-600">{message}</p>}

      {canEdit && selected.size > 0 && (
        <div className="flex flex-wrap items-center gap-2 rounded bg-slate-100 p-2 text-sm">
          <strong>{selected.size} selected</strong>
          <input aria-label="Bulk value" className={`${input} !w-40`} placeholder="Tag or brand" value={bulkValue} onChange={(e) => setBulkValue(e.target.value)} />
          <button className={btnGhost} onClick={() => runBulk('add_tags', true)}>Add tag</button>
          <button className={btnGhost} onClick={() => runBulk('remove_tags', true)}>Remove tag</button>
          <button className={btnGhost} onClick={() => runBulk('set_brand', true)}>Set brand</button>
          <button className={btnDanger} onClick={() => runBulk('delete', false)}>Delete</button>
        </div>
      )}

      <div className="overflow-x-auto rounded border border-slate-200 bg-white">
        <div className="min-w-[720px]">
          <div className="grid border-b border-slate-200 bg-slate-50 px-2 py-2 text-xs font-semibold uppercase text-slate-500" style={{ gridTemplateColumns: GRID }}>
            <input type="checkbox" aria-label="Select all" checked={allSelected} onChange={toggleAll} disabled={!canEdit} />
            {table.getHeaderGroups()[0].headers.map((h) => (
              <div key={h.id}>{flexRender(h.column.columnDef.header, h.getContext())}</div>
            ))}
          </div>
          <div ref={scrollRef} className="relative h-[520px] overflow-y-auto">
            {products.isLoading && <p className="p-4 text-sm text-slate-500">Loading…</p>}
            {!products.isLoading && !rows.length && <p className="p-4 text-sm text-slate-500">No products yet. Import a CSV or add one.</p>}
            <div style={{ height: virt.getTotalSize(), position: 'relative' }}>
              {virt.getVirtualItems().map((vi) => {
                const row = tableRows[vi.index]
                return (
                  <div key={row.id} role="row" className="absolute left-0 top-0 grid w-full items-center border-b border-slate-100 px-2 text-sm"
                    style={{ gridTemplateColumns: GRID, height: ROW_HEIGHT, transform: `translateY(${vi.start}px)` }}>
                    <input type="checkbox" aria-label={`Select ${row.original.title}`} checked={selected.has(row.original.id)} onChange={() => toggle(row.original.id)} disabled={!canEdit} />
                    {row.getVisibleCells().map((c) => (
                      <div key={c.id} className="truncate pr-2">{flexRender(c.column.columnDef.cell, c.getContext())}</div>
                    ))}
                  </div>
                )
              })}
            </div>
          </div>
        </div>
      </div>

      <div className="flex items-center justify-between text-sm text-slate-600">
        <span>{count} product(s)</span>
        <div className="flex items-center gap-2">
          <button className={btnGhost} disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>Previous</button>
          <span>Page {page} of {pageCount}</span>
          <button className={btnGhost} disabled={page >= pageCount} onClick={() => setPage((p) => p + 1)}>Next</button>
        </div>
      </div>
    </section>
  )
}
