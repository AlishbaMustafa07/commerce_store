import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { api, errorMessage } from '../../shared/api/client'
import { ErrorText, Field, btn, input } from '../../shared/components/ui'

export default function NewProductForm({ onDone }) {
  const qc = useQueryClient()
  const { register, handleSubmit } = useForm()
  const [error, setError] = useState('')
  const m = useMutation({
    // A product holds shared content; the SKU lives on its first variant.
    mutationFn: async (v) => {
      const p = await api.post('/products/', { title: v.title, brand: v.brand }).then((r) => r.data)
      if (v.sku) {
        try {
          await api.post('/variants/', { product: p.id, sku: v.sku })
        } catch (e) {
          await api.delete(`/products/${p.id}/`)
          throw e
        }
      }
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['products'] })
      onDone()
    },
    onError: (e) => setError(errorMessage(e)),
  })
  return (
    <form className="grid gap-3 rounded border border-slate-200 bg-white p-3 sm:grid-cols-4" onSubmit={handleSubmit((v) => { setError(''); m.mutate(v) })}>
      <Field label="Title"><input className={input} required {...register('title')} /></Field>
      <Field label="Brand"><input className={input} {...register('brand')} /></Field>
      <Field label="SKU"><input className={input} {...register('sku')} /></Field>
      <div className="flex items-end"><button className={btn} disabled={m.isPending}>Save product</button></div>
      <div className="sm:col-span-4"><ErrorText>{error}</ErrorText></div>
    </form>
  )
}
