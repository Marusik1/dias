import React, { useState } from 'react'
import { ColumnDef } from '@tanstack/react-table'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { apiFetch, toFormData } from '../lib/api'
import { useProject } from '../lib/useProject'
import { DataTable } from '../components/DataTable'
import { Button } from '../components/Button'
import { Input } from '../components/Input'
import { useToast } from '../lib/useToast'

export const TasksPage: React.FC = () => {
  const { projectId } = useProject()
  const { push } = useToast()
  const queryClient = useQueryClient()
  const { data } = useQuery({
    queryKey: ['tasks', projectId],
    queryFn: () => apiFetch(`/tasks?project_id=${projectId || ''}`),
    enabled: Boolean(projectId)
  })

  const [title, setTitle] = useState('')
  const [description, setDescription] = useState('')

  const create = useMutation({
    mutationFn: () =>
      apiFetch(
        '/tasks',
        { method: 'POST', body: toFormData({ project_id: projectId, title, description }) },
        true
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['tasks', projectId] })
      setTitle('')
      setDescription('')
      push('Задача создана', 'success')
    },
    onError: (err: any) => push(err.message || 'Ошибка задачи', 'error')
  })

  const columns: ColumnDef<any>[] = [
    { header: 'Задача', accessorKey: 'title' },
    { header: 'Описание', accessorKey: 'description' },
    { header: 'Статус', accessorKey: 'status' },
    { header: 'Ответственный', accessorKey: 'assignee' },
    { header: 'Срок', accessorKey: 'due_date' }
  ]

  return (
    <section className="glass grid-card p-6">
      <div className="mb-4">
        <h2 className="text-lg font-semibold">Задачи</h2>
        <p className="text-sm text-slate-500">Поручения по проекту</p>
      </div>

      {!projectId ? (
        <div className="rounded-2xl border border-dashed border-slate-300 p-8 text-center text-slate-500">
          Выберите проект
        </div>
      ) : (
        <div className="space-y-4">
          <div className="grid gap-2 rounded-2xl border border-slate-200 bg-white p-4">
            <Input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Новая задача" />
            <Input
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Описание"
            />
            <Button onClick={() => create.mutate()} disabled={!title}>
              Создать
            </Button>
          </div>
          <DataTable data={data || []} columns={columns} />
        </div>
      )}
    </section>
  )
}
