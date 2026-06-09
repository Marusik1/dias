import React, { useState } from 'react'
import { useParams } from 'react-router-dom'
import { ColumnDef } from '@tanstack/react-table'
import { useMutation, useQuery } from '@tanstack/react-query'

import { apiFetch, toFormData } from '../lib/api'
import { DataTable } from '../components/DataTable'
import { Button } from '../components/Button'
import { Input } from '../components/Input'
import { Badge } from '../components/Badge'
import { Skeleton } from '../components/Skeleton'
import { useToast } from '../lib/useToast'

export const ApprovalPage: React.FC = () => {
  const { token } = useParams()
  const { push } = useToast()
  const [comment, setComment] = useState('')
  const [done, setDone] = useState(false)
  const { data, isLoading } = useQuery({
    queryKey: ['approve', token],
    queryFn: () => apiFetch(`/approve/${token}`),
    enabled: Boolean(token)
  })

  const mutation = useMutation({
    mutationFn: (decision: string) =>
      apiFetch(`/approve/${token}/decision`, { method: 'POST', body: toFormData({ decision, comment }) }),
    onSuccess: () => {
      setDone(true)
      push('Решение сохранено', 'success')
    },
    onError: (err: any) => push(err.message || 'Ошибка решения', 'error')
  })

  const columns: ColumnDef<any>[] = [
    { header: 'Позиция', accessorKey: 'pos' },
    { header: 'Наименование', accessorKey: 'name' },
    { header: 'Кол-во', accessorKey: 'qty' },
    { header: 'Ед.', accessorKey: 'unit' },
    {
      header: 'Цена',
      cell: ({ row }) =>
        row.original.price ? row.original.price : <Badge tone="warning">Без цены</Badge>
    }
  ]

  if (isLoading) {
    return (
      <div className="glass grid-card p-6">
        <Skeleton className="h-10" />
      </div>
    )
  }

  if (!data) return null

  if (done) {
    return (
      <div className="glass grid-card p-6 text-center">
        <h2 className="text-lg font-semibold">Спасибо, решение сохранено</h2>
      </div>
    )
  }

  return (
    <div className="glass grid-card p-6">
      <div className="mb-4">
        <h2 className="text-xl font-semibold">Согласование проекта</h2>
        <p className="text-sm text-slate-500">{data.project?.project_name}</p>
      </div>
      <div className="mb-4 flex flex-wrap gap-2">
        <Badge tone="success">Закуплено: {data.items.length}</Badge>
        <Badge tone="warning">Без цены: {data.missing_price.length}</Badge>
      </div>
      <DataTable data={data.items} columns={columns} />
      <div className="mt-6 space-y-3">
        <Input value={comment} onChange={(e) => setComment(e.target.value)} placeholder="Комментарий" />
        <div className="flex flex-wrap gap-2">
          <Button onClick={() => mutation.mutate('Approved')}>Approve</Button>
          <Button tone="accent" onClick={() => mutation.mutate('Rejected')}>
            Reject
          </Button>
        </div>
      </div>
    </div>
  )
}
