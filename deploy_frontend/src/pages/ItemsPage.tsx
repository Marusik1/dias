import React, { useMemo, useState } from 'react'
import { ColumnDef } from '@tanstack/react-table'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { apiFetch } from '../lib/api'
import { useProject } from '../lib/useProject'
import { DataTable } from '../components/DataTable'
import { Input } from '../components/Input'
import { Badge } from '../components/Badge'
import { Drawer } from '../components/Drawer'
import { Skeleton } from '../components/Skeleton'
import { Modal } from '../components/Modal'
import { Button } from '../components/Button'
import { useToast } from '../lib/useToast'

export const ItemsPage: React.FC = () => {
  const { projectId } = useProject()
  const queryClient = useQueryClient()
  const { push } = useToast()
  const [q, setQ] = useState('')
  const [chip, setChip] = useState<string>('')
  const [section, setSection] = useState('')
  const [specId, setSpecId] = useState('')
  const [manufacturer, setManufacturer] = useState('')
  const [article, setArticle] = useState('')
  const [sort, setSort] = useState('')
  const [order, setOrder] = useState('asc')
  const [drawerItem, setDrawerItem] = useState<any | null>(null)
  const [confirmDelete, setConfirmDelete] = useState(false)
  const [page, setPage] = useState(0)
  const limit = 20

  const { data: specsData } = useQuery({
    queryKey: ['specs', projectId],
    queryFn: () => apiFetch(`/projects/${projectId}/specs`),
    enabled: Boolean(projectId)
  })
  const specs = (specsData || []) as any[]

  const params = new URLSearchParams()
  if (projectId) params.set('project_id', projectId)
  if (specId) params.set('spec_id', specId)
  if (q) params.set('q', q)
  if (manufacturer) params.set('manufacturer', manufacturer)
  if (article) params.set('article', article)
  if (section) params.set('section', section)
  if (chip === 'purchased') params.set('purchased', 'true')
  if (chip === 'not_purchased') params.set('purchased', 'false')
  if (chip === 'missing_price') params.set('missing_price', 'true')
  if (chip === 'has_comment') params.set('has_comment', 'true')
  if (chip === 'has_note') params.set('has_note', 'true')
  if (sort) params.set('sort', sort)
  if (order) params.set('order', order)
  params.set('limit', String(limit))
  params.set('offset', String(page * limit))

  const { data, isLoading } = useQuery({
    queryKey: ['items', projectId, specId, q, chip, section, manufacturer, article, sort, order, page],
    queryFn: () => apiFetch(`/items?${params.toString()}`),
    enabled: Boolean(projectId)
  })

  const { data: logsData } = useQuery({
    queryKey: ['logs', drawerItem?.item_id],
    queryFn: () => apiFetch(`/logs?item_id=${drawerItem?.item_id}`),
    enabled: Boolean(drawerItem)
  })

  const { data: provData } = useQuery({
    queryKey: ['provenance', drawerItem?.item_id],
    queryFn: () => apiFetch(`/items/${drawerItem?.item_id}/provenance`),
    enabled: Boolean(drawerItem)
  })

  const deleteMutation = useMutation({
    mutationFn: async () => apiFetch(`/items/${drawerItem?.item_id}`, { method: 'DELETE' }, true),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['items'] })
      setConfirmDelete(false)
      setDrawerItem(null)
      push('Позиция удалена', 'success')
    },
    onError: (err: any) => push(err.message || 'Ошибка удаления', 'error')
  })

  const items = (data?.items || []) as any[]
  const sections = (data?.sections || []) as string[]
  const manufacturers = (data?.manufacturers || []) as string[]
  const total = data?.total || 0

  const columns = useMemo<ColumnDef<any>[]>(
    () => [
      { header: 'Позиция', accessorKey: 'pos' },
      {
        header: 'Наименование',
        accessorKey: 'name',
        cell: ({ row }) => (
          <div>
            <div className="flex items-center gap-2">
              <div className="font-semibold">{row.original.name}</div>
              {row.original.spec_name && <Badge tone="info">Источник: {row.original.spec_name}</Badge>}
            </div>
            {row.original.extra_lines && (
              <div className="text-xs text-slate-500 line-clamp-2">{row.original.extra_lines}</div>
            )}
          </div>
        )
      },
      { header: 'Производитель', accessorKey: 'manufacturer' },
      { header: 'Артикул', accessorKey: 'article' },
      { header: 'Кол-во', accessorKey: 'qty' },
      { header: 'Ед.', accessorKey: 'unit' },
      { header: 'Завод', accessorKey: 'vendor' },
      {
        header: 'Статус',
        cell: ({ row }) =>
          row.original.purchased ? <Badge tone="success">Закуплено</Badge> : <Badge>Не закуплено</Badge>
      }
    ],
    []
  )

  return (
    <section className="glass grid-card p-6">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-lg font-semibold">База позиций</h2>
          <p className="text-sm text-slate-500">Единый список по всем спецификациям</p>
        </div>
        <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Поиск по наименованию" />
      </div>

      <div className="mb-4 flex flex-wrap gap-2">
        {[
          { id: '', label: 'Все' },
          { id: 'purchased', label: 'Закуплено' },
          { id: 'not_purchased', label: 'Не закуплено' },
          { id: 'missing_price', label: 'Закуплено без цены' },
          { id: 'has_comment', label: 'Есть комментарий' },
          { id: 'has_note', label: 'Есть примечание' }
        ].map((chipItem) => (
          <button
            key={chipItem.id}
            onClick={() => setChip(chipItem.id)}
            className={`rounded-full px-4 py-2 text-xs font-semibold ${
              chip === chipItem.id ? 'bg-ink text-white' : 'bg-white text-ink border border-slate-200'
            }`}
          >
            {chipItem.label}
          </button>
        ))}
        <select
          className="rounded-full border border-slate-200 bg-white px-4 py-2 text-xs font-semibold"
          value={specId}
          onChange={(e) => setSpecId(e.target.value)}
        >
          <option value="">Все спецификации</option>
          {specs.map((s) => (
            <option key={s.spec_id} value={s.spec_id}>
              {s.spec_name}
            </option>
          ))}
        </select>
        <select
          className="rounded-full border border-slate-200 bg-white px-4 py-2 text-xs font-semibold"
          value={section}
          onChange={(e) => setSection(e.target.value)}
        >
          <option value="">Все разделы</option>
          {sections.map((s) => (
            <option key={s} value={s}>
              {s}
            </option>
          ))}
        </select>
        <input
          list="manufacturer-list"
          className="rounded-full border border-slate-200 bg-white px-4 py-2 text-xs font-semibold"
          value={manufacturer}
          onChange={(e) => setManufacturer(e.target.value)}
          placeholder="Производитель"
        />
        <datalist id="manufacturer-list">
          {manufacturers.map((m) => (
            <option key={m} value={m} />
          ))}
        </datalist>
        <Input
          value={article}
          onChange={(e) => setArticle(e.target.value)}
          placeholder="Артикул"
          className="max-w-[160px]"
        />
        <select
          className="rounded-full border border-slate-200 bg-white px-4 py-2 text-xs font-semibold"
          value={sort}
          onChange={(e) => setSort(e.target.value)}
        >
          <option value="">Сортировка</option>
          <option value="pos">Позиция</option>
          <option value="name">Наименование</option>
          <option value="qty">Кол-во</option>
          <option value="vendor">Завод</option>
          <option value="price">Цена</option>
        </select>
        <select
          className="rounded-full border border-slate-200 bg-white px-4 py-2 text-xs font-semibold"
          value={order}
          onChange={(e) => setOrder(e.target.value)}
        >
          <option value="asc">По возрастанию</option>
          <option value="desc">По убыванию</option>
        </select>
      </div>

      {!projectId ? (
        <div className="rounded-2xl border border-dashed border-slate-300 p-8 text-center text-slate-500">
          Выберите проект
        </div>
      ) : isLoading ? (
        <div className="space-y-3">
          <Skeleton className="h-12" />
          <Skeleton className="h-12" />
          <Skeleton className="h-12" />
        </div>
      ) : items.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-slate-300 p-8 text-center text-slate-500">
          Пусто. Импортируйте спецификации или измените фильтры.
        </div>
      ) : (
        <DataTable data={items} columns={columns} onRowClick={(row) => setDrawerItem(row)} />
      )}

      <div className="mt-4 flex items-center justify-between text-sm text-slate-500">
        <span>
          Показано {items.length} из {total}
        </span>
        <div className="flex items-center gap-2">
          <button
            onClick={() => setPage((p) => Math.max(p - 1, 0))}
            disabled={page === 0}
            className="rounded-full border border-slate-200 px-3 py-1"
          >
            Назад
          </button>
          <button
            onClick={() => setPage((p) => ((p + 1) * limit < total ? p + 1 : p))}
            className="rounded-full border border-slate-200 px-3 py-1"
          >
            Далее
          </button>
        </div>
      </div>

      <Drawer open={Boolean(drawerItem)} onClose={() => setDrawerItem(null)} title="Детали позиции">
        {drawerItem && (
          <div className="space-y-4 text-sm">
            <div>
              <div className="text-xs uppercase text-slate-400">Наименование</div>
              <div className="text-base font-semibold">{drawerItem.name}</div>
            </div>
            <div className="grid gap-2 rounded-2xl border border-slate-200 bg-slate-50 p-4">
              <div>Файл: {drawerItem.source_file}</div>
              <div>Лист: {drawerItem.source_sheet}</div>
              <div>Строки: {drawerItem.source_row_start} - {drawerItem.source_row_end}</div>
              <div>Раздел: {drawerItem.section}</div>
              <div>Спецификация: {drawerItem.spec_name || drawerItem.spec_id}</div>
            </div>
            {drawerItem.extra_lines && (
              <div>
                <div className="text-xs uppercase text-slate-400">Доп. строки</div>
                <pre className="whitespace-pre-wrap rounded-2xl bg-slate-100 p-3 text-xs">
                  {drawerItem.extra_lines}
                </pre>
              </div>
            )}
            <div>
              <div className="text-xs uppercase text-slate-400">Источник полей</div>
              <div className="space-y-2">
                {(provData || []).map((prov: any) => (
                  <div key={prov.prov_id} className="rounded-xl border border-slate-200 bg-white p-3">
                    <div className="text-xs text-slate-500">
                      {prov.field_name} • {prov.spec_name} • {prov.source_sheet}:{prov.source_row}
                    </div>
                    <div className="text-xs text-slate-600">{prov.raw_value}</div>
                  </div>
                ))}
                {!provData?.length && <div className="text-xs text-slate-500">Нет данных</div>}
              </div>
            </div>
            <div>
              <div className="text-xs uppercase text-slate-400">История (Logs)</div>
              <div className="space-y-2">
                {(logsData || []).map((log: any) => (
                  <div key={log.log_id} className="rounded-xl border border-slate-200 bg-white p-3">
                    <div className="text-xs text-slate-500">{log.ts} • {log.action}</div>
                    <div className="text-xs text-slate-600">{log.payload_json}</div>
                  </div>
                ))}
                {!logsData?.length && <div className="text-xs text-slate-500">Нет записей</div>}
              </div>
            </div>
            <div className="pt-2">
              <Button tone="accent" onClick={() => setConfirmDelete(true)}>
                Удалить позицию
              </Button>
              <div className="mt-2 text-xs text-slate-400">
                Удаление безвозвратно. Позиция, закупка и источник будут удалены.
              </div>
            </div>
          </div>
        )}
      </Drawer>

      <Modal open={confirmDelete} onClose={() => setConfirmDelete(false)}>
        <div className="space-y-3">
          <h2 className="text-lg font-semibold">Удалить позицию?</h2>
          <p className="text-sm text-slate-500">
            Вы удаляете запись безвозвратно. Действие нельзя отменить.
          </p>
          <div className="flex gap-2">
            <Button tone="ghost" onClick={() => setConfirmDelete(false)}>
              Отмена
            </Button>
            <Button tone="accent" onClick={() => deleteMutation.mutate()}>
              Удалить
            </Button>
          </div>
        </div>
      </Modal>
    </section>
  )
}
