import React, { useMemo, useState } from 'react'
import { ColumnDef } from '@tanstack/react-table'
import { useMutation } from '@tanstack/react-query'

import { apiFetch } from '../lib/api'
import { DataTable } from '../components/DataTable'
import { Button } from '../components/Button'
import { Badge } from '../components/Badge'
import { Skeleton } from '../components/Skeleton'
import { useToast } from '../lib/useToast'

export const ConverterPage: React.FC = () => {
  const { push } = useToast()
  const [file, setFile] = useState<File | null>(null)
  const [preview, setPreview] = useState<any | null>(null)

  const previewMutation = useMutation({
    mutationFn: async () => {
      if (!file) throw new Error('Выберите файл')
      const form = new FormData()
      form.append('file', file)
      return apiFetch('/converter/preview', { method: 'POST', body: form })
    },
    onSuccess: (res: any) => {
      setPreview(res)
      push('Предпросмотр готов', 'success')
    },
    onError: (err: any) => push(err.message || 'Ошибка анализа', 'error')
  })

  const exportReady = async () => {
    if (!preview?.file_id) return
    const form = new FormData()
    form.append('file_id', preview.file_id)
    const res = await apiFetch('/converter/export', { method: 'POST', body: form })
    if (!(res instanceof Response)) return
    const blob = await res.blob()
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.setAttribute('download', 'READY.xlsx')
    link.click()
    URL.revokeObjectURL(url)
  }

  const columns = useMemo<ColumnDef<any>[]>(
    () =>
      (preview?.headers || []).map((header: string, idx: number) => ({
        header,
        cell: ({ row }) => row.original[idx]
      })),
    [preview]
  )

  const rows = preview?.rows || []

  return (
    <section className="glass grid-card p-6">
      <div className="mb-4">
        <h2 className="text-lg font-semibold">Конвертер спецификации (RAW → READY)</h2>
        <p className="text-sm text-slate-500">Загрузите XLSX или PDF и получите READY Excel</p>
      </div>

      <div className="mb-4 grid gap-3 rounded-2xl border border-dashed border-slate-300 p-6 text-sm text-slate-500">
        <input type="file" accept=".xlsx,.xls,.pdf" onChange={(e) => setFile(e.target.files?.[0] || null)} />
        <Button onClick={() => previewMutation.mutate()}>
          {previewMutation.isPending ? 'Анализ...' : 'Сформировать предпросмотр'}
        </Button>
      </div>

      {previewMutation.isPending ? (
        <Skeleton className="h-12" />
      ) : preview ? (
        <div className="space-y-4">
          <div className="flex flex-wrap gap-2">
            <Badge tone="info">Всего строк: {rows.length}</Badge>
            <Badge tone="success">Секции: {preview.stats?.sections ?? 0}</Badge>
            <Badge>Items: {preview.stats?.items ?? 0}</Badge>
            <Badge>Continuation: {preview.stats?.continuations ?? 0}</Badge>
          </div>

          {preview.warnings?.length ? (
            <div className="rounded-2xl border border-amber-200 bg-amber-50 p-4 text-xs text-amber-800">
              <div className="mb-2 font-semibold">Warnings</div>
              <ul className="list-disc pl-4">
                {preview.warnings.map((w: string, idx: number) => (
                  <li key={idx}>{w}</li>
                ))}
              </ul>
            </div>
          ) : null}

          <DataTable data={rows} columns={columns} />

          <div>
            <Button tone="accent" onClick={exportReady}>
              Скачать READY Excel
            </Button>
          </div>
        </div>
      ) : (
        <div className="rounded-2xl border border-dashed border-slate-300 p-8 text-center text-slate-500">
          Загрузите файл для предпросмотра
        </div>
      )}
    </section>
  )
}
