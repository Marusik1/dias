import React, { useMemo, useRef, useState } from 'react'
import { ColumnDef } from '@tanstack/react-table'
import { useMutation } from '@tanstack/react-query'

import { apiFetch, API_URL } from '../lib/api'
import { DataTable } from '../components/DataTable'
import { Button } from '../components/Button'
import { Badge } from '../components/Badge'
import { Skeleton } from '../components/Skeleton'
import { useToast } from '../lib/useToast'

type PdfPage = {
  page_index: number
  width: number
  height: number
  image_url: string
}

type PdfArea = {
  id: string
  page_index: number
  bbox_norm: [number, number, number, number]
  kind: 'table'
}

type DragState = {
  start: { x: number; y: number }
  current: { x: number; y: number }
}

const clamp01 = (value: number) => Math.min(1, Math.max(0, value))

const makeAreaId = () => {
  if (typeof crypto !== 'undefined' && 'randomUUID' in crypto) {
    return crypto.randomUUID()
  }
  return `area_${Date.now()}_${Math.random().toString(16).slice(2)}`
}

export const ConverterPage: React.FC = () => {
  const { push } = useToast()
  const [file, setFile] = useState<File | null>(null)
  const [preview, setPreview] = useState<any | null>(null)
  const [ready, setReady] = useState<any | null>(null)
  const [areas, setAreas] = useState<PdfArea[]>([])
  const [currentPageIndex, setCurrentPageIndex] = useState(0)
  const [selecting, setSelecting] = useState(false)
  const [drag, setDrag] = useState<DragState | null>(null)
  const pageRef = useRef<HTMLDivElement | null>(null)

  const previewMutation = useMutation({
    mutationFn: async () => {
      if (!file) throw new Error('Выберите файл')
      const form = new FormData()
      form.append('file', file)
      return apiFetch('/converter/preview', { method: 'POST', body: form })
    },
    onSuccess: (res: any) => {
      setPreview(res)
      setReady(null)
      if (res?.suggested_areas?.length) {
        setAreas(
          res.suggested_areas.map((area: any) => ({
            id: makeAreaId(),
            page_index: area.page_index,
            bbox_norm: area.bbox_norm,
            kind: 'table'
          }))
        )
      } else {
        setAreas([])
      }
      if (res?.pages?.length) {
        setCurrentPageIndex(res.pages[0].page_index)
      }
      push('Предпросмотр готов', 'success')
    },
    onError: (err: any) => push(err.message || 'Ошибка анализа', 'error')
  })

  const applyAreasMutation = useMutation({
    mutationFn: async () => {
      if (!preview?.file_id) throw new Error('Сначала загрузите файл')
      if (!areas.length) throw new Error('Выделите области таблицы')
      const payload = {
        file_id: preview.file_id,
        areas: areas.map(({ id, ...rest }) => rest)
      }
      return apiFetch('/converter/apply-areas', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      })
    },
    onSuccess: (res: any) => {
      setReady(res)
      push('READY предпросмотр готов', 'success')
    },
    onError: (err: any) => push(err.message || 'Ошибка обработки', 'error')
  })

  const exportReady = async () => {
    if (!preview?.file_id) return
    if (!areas.length) {
      push('Выделите области таблицы', 'error')
      return
    }
    const payload = {
      file_id: preview.file_id,
      areas: areas.map(({ id, ...rest }) => rest)
    }
    const res = await apiFetch('/converter/export', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    })
    if (!(res instanceof Response)) return
    const blob = await res.blob()
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.setAttribute('download', 'READY.xlsx')
    link.click()
    URL.revokeObjectURL(url)
  }

  const pages: PdfPage[] = preview?.pages || []
  const isPdf = Boolean(pages.length)
  const pageIndices = pages.map((page) => page.page_index)
  const pageIndex = pageIndices.includes(currentPageIndex)
    ? currentPageIndex
    : pageIndices[0] ?? 0
  const currentPage = pages.find((page) => page.page_index === pageIndex)
  const pageAreas = useMemo(
    () => areas.filter((area) => area.page_index === pageIndex),
    [areas, pageIndex]
  )

  const rawHeaders: string[] = preview?.raw?.headers || preview?.headers || []
  const rawRows: any[] = preview?.raw?.rows || preview?.rows || []

  const { columns: rawColumns, rows: rawTableRows } = useMemo(() => {
    const hidden = new Set(['лист', 'sheet'])
    const visibleIndices = rawHeaders
      .map((header, idx) => ({ header, idx }))
      .filter(({ header }) => !hidden.has(String(header || '').trim().toLowerCase()))
      .map(({ idx }) => idx)
    const mappedRows = rawRows.map((row: any[]) => visibleIndices.map((idx) => row[idx]))
    const mappedColumns: ColumnDef<any>[] = visibleIndices.map((idx, outIdx) => ({
      header: rawHeaders[idx],
      cell: ({ row }) => row.original[outIdx]
    }))
    return { columns: mappedColumns, rows: mappedRows }
  }, [rawHeaders, rawRows])

  const readyColumns: ColumnDef<any>[] = useMemo(() => {
    const headers: string[] = ready?.headers || []
    return headers.map((header, idx) => ({
      header,
      cell: ({ row }) => row.original[idx]
    }))
  }, [ready])

  const readyRows: any[] = ready?.rows || []

  const getNormPoint = (event: React.MouseEvent) => {
    const rect = pageRef.current?.getBoundingClientRect()
    if (!rect) return null
    const x = clamp01((event.clientX - rect.left) / rect.width)
    const y = clamp01((event.clientY - rect.top) / rect.height)
    return { x, y }
  }

  const handleMouseDown = (event: React.MouseEvent) => {
    if (!selecting) return
    const point = getNormPoint(event)
    if (!point) return
    setDrag({ start: point, current: point })
  }

  const handleMouseMove = (event: React.MouseEvent) => {
    if (!drag) return
    const point = getNormPoint(event)
    if (!point) return
    setDrag({ ...drag, current: point })
  }

  const handleMouseUp = () => {
    if (!drag) return
    const x0 = Math.min(drag.start.x, drag.current.x)
    const y0 = Math.min(drag.start.y, drag.current.y)
    const x1 = Math.max(drag.start.x, drag.current.x)
    const y1 = Math.max(drag.start.y, drag.current.y)
    setDrag(null)
    if (x1 - x0 < 0.01 || y1 - y0 < 0.01) return
    setAreas((prev) => [
      ...prev,
      {
        id: makeAreaId(),
        page_index: pageIndex,
        bbox_norm: [x0, y0, x1, y1],
        kind: 'table'
      }
    ])
  }

  const handleClearAreas = () => setAreas([])

  const handleApplySuggested = () => {
    if (!preview?.suggested_areas?.length) return
    setAreas(
      preview.suggested_areas.map((area: any) => ({
        id: makeAreaId(),
        page_index: area.page_index,
        bbox_norm: area.bbox_norm,
        kind: 'table'
      }))
    )
  }

  return (
    <section className="glass grid-card p-6">
      <div className="mb-4">
        <h2 className="text-lg font-semibold">Конвертер спецификации (PDF → XLSX)</h2>
        <p className="text-sm text-slate-500">Загрузите PDF и выделите области таблицы</p>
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
        <div className="space-y-6">
          {isPdf ? (
            <>
              <div className="flex flex-wrap gap-2">
                <Badge tone="info">Страниц: {pages.length}</Badge>
                <Badge tone="success">Областей: {areas.length}</Badge>
                {preview?.missing_pages?.length ? (
                  <Badge tone="warning">Нет областей: {preview.missing_pages.join(', ')}</Badge>
                ) : null}
              </div>

              {preview?.warnings?.length ? (
                <div className="rounded-2xl border border-amber-200 bg-amber-50 p-4 text-xs text-amber-800">
                  <div className="mb-2 font-semibold">Warnings</div>
                  <ul className="list-disc pl-4">
                    {preview.warnings.map((w: string, idx: number) => (
                      <li key={idx}>{w}</li>
                    ))}
                  </ul>
                </div>
              ) : null}

              <div className="flex flex-wrap items-center gap-2">
                <Button tone={selecting ? 'accent' : 'light'} onClick={() => setSelecting((v) => !v)}>
                  {selecting ? 'Выделение включено' : 'Режим выделения'}
                </Button>
                <Button tone="light" onClick={handleClearAreas}>
                  Очистить области
                </Button>
                {preview?.suggested_areas?.length ? (
                  <Button tone="light" onClick={handleApplySuggested}>
                    Автовыделение
                  </Button>
                ) : null}
                <div className="ml-auto flex items-center gap-2">
                  <Button
                    tone="light"
                    onClick={() => {
                      const idx = Math.max(0, pageIndices.indexOf(pageIndex) - 1)
                      const next = pageIndices[idx]
                      if (next !== undefined) setCurrentPageIndex(next)
                    }}
                    disabled={pageIndices.indexOf(pageIndex) <= 0}
                  >
                    Назад
                  </Button>
                  <div className="text-xs text-slate-500">
                    Страница {pageIndices.indexOf(pageIndex) + 1}/{pageIndices.length}
                  </div>
                  <Button
                    tone="light"
                    onClick={() => {
                      const idx = Math.min(pageIndices.length - 1, pageIndices.indexOf(pageIndex) + 1)
                      const next = pageIndices[idx]
                      if (next !== undefined) setCurrentPageIndex(next)
                    }}
                    disabled={pageIndices.indexOf(pageIndex) >= pageIndices.length - 1}
                  >
                    Вперёд
                  </Button>
                </div>
              </div>

              {currentPage ? (
                <div className="rounded-2xl border border-slate-200 bg-white p-4">
                  <div className="relative inline-block" ref={pageRef}>
                    <img
                      src={`${API_URL}${currentPage.image_url}`}
                      alt={`Страница ${currentPage.page_index + 1}`}
                      className="max-w-full"
                    />
                    <div
                      className={`absolute inset-0 ${selecting ? 'cursor-crosshair' : ''}`}
                      onMouseDown={handleMouseDown}
                      onMouseMove={handleMouseMove}
                      onMouseUp={handleMouseUp}
                      onMouseLeave={() => setDrag(null)}
                    >
                      {pageAreas.map((area) => {
                        const [x0, y0, x1, y1] = area.bbox_norm
                        const style = {
                          left: `${x0 * 100}%`,
                          top: `${y0 * 100}%`,
                          width: `${(x1 - x0) * 100}%`,
                          height: `${(y1 - y0) * 100}%`
                        }
                        return (
                          <div
                            key={area.id}
                            className="absolute rounded border-2 border-amber-400 bg-amber-200/20"
                            style={style}
                          >
                            <button
                              className="absolute right-1 top-1 rounded bg-white/80 px-1 text-xs"
                              onClick={(event) => {
                                event.stopPropagation()
                                setAreas((prev) => prev.filter((item) => item.id !== area.id))
                              }}
                            >
                              ×
                            </button>
                          </div>
                        )
                      })}
                      {drag ? (() => {
                        const x0 = Math.min(drag.start.x, drag.current.x)
                        const y0 = Math.min(drag.start.y, drag.current.y)
                        const x1 = Math.max(drag.start.x, drag.current.x)
                        const y1 = Math.max(drag.start.y, drag.current.y)
                        return (
                          <div
                            className="absolute rounded border-2 border-amber-600 bg-amber-200/20"
                            style={{
                              left: `${x0 * 100}%`,
                              top: `${y0 * 100}%`,
                              width: `${(x1 - x0) * 100}%`,
                              height: `${(y1 - y0) * 100}%`
                            }}
                          />
                        )
                      })() : null}
                    </div>
                  </div>

                  {areas.length ? (
                    <div className="mt-4 space-y-2 text-xs text-slate-500">
                      {areas.map((area) => (
                        <div key={area.id} className="flex items-center justify-between">
                          <span>
                            Стр. {area.page_index + 1} · [{area.bbox_norm.map((v) => v.toFixed(3)).join(', ')}]
                          </span>
                          <Button
                            tone="light"
                            className="px-3 py-1 text-xs"
                            onClick={() => setAreas((prev) => prev.filter((item) => item.id !== area.id))}
                          >
                            Удалить
                          </Button>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <div className="mt-4 text-xs text-slate-500">Выделите область таблицы на странице.</div>
                  )}
                </div>
              ) : null}

              <div className="flex flex-wrap gap-2">
                <Button tone="accent" onClick={() => applyAreasMutation.mutate()}>
                  {applyAreasMutation.isPending ? 'Обработка...' : 'Применить (READY предпросмотр)'}
                </Button>
                <Button tone="light" onClick={exportReady}>
                  Скачать READY Excel
                </Button>
              </div>

              {applyAreasMutation.isPending ? (
                <Skeleton className="h-12" />
              ) : ready ? (
                <div className="space-y-4">
                  <div className="flex flex-wrap gap-2">
                    <Badge tone="success">Секции: {ready.stats?.sections ?? 0}</Badge>
                    <Badge>Items: {ready.stats?.items ?? 0}</Badge>
                    <Badge>Continuation: {ready.stats?.continuations ?? 0}</Badge>
                  </div>

                  {ready.warnings?.length ? (
                    <div className="rounded-2xl border border-amber-200 bg-amber-50 p-4 text-xs text-amber-800">
                      <div className="mb-2 font-semibold">Warnings</div>
                      <ul className="list-disc pl-4">
                        {ready.warnings.map((w: string, idx: number) => (
                          <li key={idx}>{w}</li>
                        ))}
                      </ul>
                    </div>
                  ) : null}

                  <DataTable data={readyRows} columns={readyColumns} />
                </div>
              ) : null}
            </>
          ) : (
            <div className="space-y-4">
              {rawTableRows.length ? <DataTable data={rawTableRows} columns={rawColumns} /> : null}
              <div className="rounded-2xl border border-dashed border-slate-300 p-6 text-sm text-slate-500">
                Для PDF используйте выделение областей. Для XLSX предпросмотр доступен, экспорт требует
                сопоставления колонок.
              </div>
            </div>
          )}
        </div>
      ) : (
        <div className="rounded-2xl border border-dashed border-slate-300 p-8 text-center text-slate-500">
          Загрузите файл для предпросмотра
        </div>
      )}
    </section>
  )
}
