import React, { useEffect, useMemo, useState } from 'react'
import { ColumnDef } from '@tanstack/react-table'
import { useMutation, useQuery } from '@tanstack/react-query'

import { apiFetch, toFormData } from '../lib/api'
import { useProject } from '../lib/useProject'
import { DataTable } from '../components/DataTable'
import { Badge } from '../components/Badge'
import { Tabs } from '../components/Tabs'
import { Input } from '../components/Input'
import { Button } from '../components/Button'
import { Skeleton } from '../components/Skeleton'
import { useToast } from '../lib/useToast'

export const ProcurementPage: React.FC = () => {
  const { projectId } = useProject()
  const { push } = useToast()
  const [tab, setTab] = useState('pending')
  const [items, setItems] = useState<any[]>([])
  const [offset, setOffset] = useState(0)
  const limit = 300
  const [editingPriceId, setEditingPriceId] = useState<string | null>(null)
  const [priceDrafts, setPriceDrafts] = useState<Record<string, string>>({})

  const { data, isLoading } = useQuery({
    queryKey: ['procurement-items', projectId, tab, offset],
    queryFn: () =>
      apiFetch(
        `/items?project_id=${projectId || ''}&purchased=${tab === 'purchased'}&limit=${limit}&offset=${offset}`
      ),
    enabled: Boolean(projectId),
    keepPreviousData: true
  })

  const { data: summary } = useQuery({
    queryKey: ['procurement-summary', projectId],
    queryFn: () => apiFetch(`/projects/${projectId}/summary`),
    enabled: Boolean(projectId)
  })

  useEffect(() => {
    if (!data?.items) return
    setItems((prev) => (offset === 0 ? data.items : [...prev, ...data.items]))
  }, [data])

  useEffect(() => {
    setOffset(0)
    setItems([])
  }, [tab, projectId])

  useEffect(() => {
    setEditingPriceId(null)
  }, [projectId])

  const mutation = useMutation({
    mutationFn: ({ itemId, payload }: { itemId: string; payload: any }) =>
      apiFetch(`/procurement/${itemId}`, { method: 'PATCH', body: toFormData(payload) }, true),
    onError: (err: any, vars, context: any) => {
      if (context?.prev) setItems(context.prev)
      push(err.message || 'Ошибка обновления', 'error')
    }
  })

  const createTask = useMutation({
    mutationFn: (item: any) =>
      apiFetch(
        '/tasks',
        { method: 'POST', body: toFormData({ project_id: item.project_id, title: `Уточнить цену: ${item.name}` }) },
        true
      ),
    onSuccess: () => push('Задача создана', 'success'),
    onError: (err: any) => push(err.message || 'Ошибка задачи', 'error')
  })

  const onTogglePurchased = (item: any, next: boolean) => {
    const prev = [...items]
    setItems((current) => {
      const updated = current.map((row) =>
        row.item_id === item.item_id ? { ...row, purchased: next } : row
      )
      const shouldKeep = tab === 'purchased' ? next : !next
      return shouldKeep ? updated : updated.filter((row) => row.item_id !== item.item_id)
    })
    if (next) {
      setTab('purchased')
      setEditingPriceId(item.item_id)
      setPriceDrafts((d) => ({ ...d, [item.item_id]: String(item.price || '') }))
    }
    mutation.mutate(
      { itemId: item.item_id, payload: { purchased: next } },
      { onMutate: () => ({ prev }) }
    )
  }

  const savePrice = (itemId: string) => {
    const value = priceDrafts[itemId]
    mutation.mutate(
      { itemId, payload: { price: value ? Number(value) : '' } },
      {
        onSuccess: (res: any) => {
          setItems((current) =>
            current.map((row) => (row.item_id === itemId ? { ...row, price: res.price } : row))
          )
          setEditingPriceId(null)
          push('Цена сохранена', 'success')
        }
      }
    )
  }

  const rows = items
  const approvalStatus = summary?.approval_status || 'Draft'
  const priceLocked = approvalStatus === 'OnApproval'

  const columns = useMemo<ColumnDef<any>[]>(
    () => [
      {
        header: '✓',
        cell: ({ row }) => (
          <input
            type="checkbox"
            checked={Boolean(row.original.purchased)}
            onChange={(e) => onTogglePurchased(row.original, e.target.checked)}
          />
        )
      },
      { header: 'Позиция', accessorKey: 'pos' },
      {
        header: 'Наименование',
        accessorKey: 'name',
        cell: ({ row }) => (
          <div>
            <div className="font-semibold">{row.original.name}</div>
            <div className="text-xs text-slate-500">{row.original.vendor}</div>
          </div>
        )
      },
      { header: 'Производитель', accessorKey: 'manufacturer' },
      { header: 'Артикул', accessorKey: 'article' },
      { header: 'Кол-во', accessorKey: 'qty' },
      { header: 'Ед.', accessorKey: 'unit' },
      {
        header: 'Цена',
        cell: ({ row }) => {
          const item = row.original
          const isEditing = editingPriceId === item.item_id
          const missing = item.purchased && (item.price === null || item.price === '')
          return (
            <div className={`rounded-xl ${missing ? 'bg-amber-50' : ''} p-2`}>
              {priceLocked ? (
                <div className="text-xs text-slate-500">{item.price || '—'}</div>
              ) : isEditing ? (
                <Input
                  autoFocus
                  value={priceDrafts[item.item_id] || ''}
                  onChange={(e) =>
                    setPriceDrafts((d) => ({ ...d, [item.item_id]: e.target.value }))
                  }
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') savePrice(item.item_id)
                    if (e.key === 'Escape') setEditingPriceId(null)
                  }}
                />
              ) : (
                <button
                  onClick={() => {
                    setEditingPriceId(item.item_id)
                    setPriceDrafts((d) => ({ ...d, [item.item_id]: String(item.price || '') }))
                  }}
                  className="text-left text-sm"
                >
                  {item.price || '—'}
                </button>
              )}
              {missing && <Badge tone="warning">Нужна цена</Badge>}
            </div>
          )
        }
      },
      {
        header: 'Поставщик',
        cell: ({ row }) => <span className="text-xs">{row.original.supplier || '—'}</span>
      },
      {
        header: 'Комментарий',
        cell: ({ row }) => <span className="text-xs">{row.original.comment || '—'}</span>
      },
      {
        header: 'Примечание',
        cell: ({ row }) => <span className="text-xs">{row.original.note || '—'}</span>
      },
      {
        header: 'Действия',
        cell: ({ row }) => (
          <Button tone="ghost" onClick={() => createTask.mutate(row.original)}>
            Создать задачу: уточнить цену
          </Button>
        )
      }
    ],
    [editingPriceId, priceDrafts, priceLocked]
  )

  return (
    <section className="glass grid-card p-6">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-lg font-semibold">Закупка</h2>
          <p className="text-sm text-slate-500">Статусы, цены и поставщики</p>
        </div>
        {priceLocked && <Badge tone="warning">На согласовании — цены заблокированы</Badge>}
      </div>

      {!projectId ? (
        <div className="rounded-2xl border border-dashed border-slate-300 p-8 text-center text-slate-500">
          Выберите проект
        </div>
      ) : isLoading ? (
        <div className="space-y-3">
          <Skeleton className="h-12" />
          <Skeleton className="h-12" />
        </div>
      ) : (
        <div className="space-y-4">
          <div className="flex flex-wrap gap-3">
            <Badge>Всего: {summary?.total ?? 0}</Badge>
            <Badge tone="success">Закуплено: {summary?.purchased ?? 0}</Badge>
            <Badge tone="warning">Без цены: {summary?.missing_price ?? 0}</Badge>
            <Badge>Не закуплено: {summary?.not_purchased ?? 0}</Badge>
          </div>

          <Tabs
            tabs={[
              { id: 'pending', label: 'Не закуплено' },
              { id: 'purchased', label: 'Закуплено' }
            ]}
            active={tab}
            onChange={setTab}
          />

          {rows.length === 0 ? (
            <div className="rounded-2xl border border-dashed border-slate-300 p-8 text-center text-slate-500">
              Нет позиций
            </div>
          ) : (
            <div className="space-y-3">
              <DataTable data={rows} columns={columns} />
              {data?.total && rows.length < data.total ? (
                <div className="flex items-center justify-between text-xs text-slate-500">
                  <span>
                    Показано {rows.length} из {data.total}
                  </span>
                  <Button tone="ghost" onClick={() => setOffset((o) => o + limit)}>
                    Показать ещё
                  </Button>
                </div>
              ) : null}
            </div>
          )}
        </div>
      )}
    </section>
  )
}
