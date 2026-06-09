import React, { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { apiFetch } from '../lib/api'
import { useProject } from '../lib/useProject'
import { Button } from '../components/Button'
import { Input } from '../components/Input'
import { Badge } from '../components/Badge'
import { Skeleton } from '../components/Skeleton'
import { Modal } from '../components/Modal'
import { useToast } from '../lib/useToast'

export const ProjectsPage: React.FC = () => {
  const { projectId, setProjectId } = useProject()
  const queryClient = useQueryClient()
  const { push } = useToast()
  const { data, isLoading } = useQuery({ queryKey: ['projects'], queryFn: () => apiFetch('/projects') })
  const projects = (data || []) as any[]
  const selected = useMemo(
    () => projects.find((p) => p.project_id === projectId) || null,
    [projects, projectId]
  )

  const { data: specsData } = useQuery({
    queryKey: ['specs', projectId],
    queryFn: () => apiFetch(`/projects/${projectId}/specs`),
    enabled: Boolean(projectId)
  })
  const specs = (specsData || []) as any[]

  const [projectName, setProjectName] = useState('')
  const [emails, setEmails] = useState('')
  const [includeMissing, setIncludeMissing] = useState(false)
  const [files, setFiles] = useState<FileList | null>(null)
  const [createOpen, setCreateOpen] = useState(false)
  const [deleteOpen, setDeleteOpen] = useState(false)

  const createProject = useMutation({
    mutationFn: async () => {
      return apiFetch(
        '/projects',
        {
          method: 'POST',
          body: new URLSearchParams({
            project_name: projectName,
            emails,
            include_missing_price: String(includeMissing)
          })
        },
        true
      )
    },
    onSuccess: (res: any) => {
      queryClient.invalidateQueries({ queryKey: ['projects'] })
      setProjectName('')
      setEmails('')
      setIncludeMissing(false)
      setCreateOpen(false)
      setProjectId(res.project_id)
      push('Проект создан', 'success')
    },
    onError: (err: any) => push(err.message || 'Ошибка создания', 'error')
  })

  const uploadSpec = useMutation({
    mutationFn: async () => {
      if (!files || files.length === 0) throw new Error('Выберите файлы')
      if (!projectId) throw new Error('Выберите проект')
      const form = new FormData()
      Array.from(files).forEach((file) => form.append('files', file))
      return apiFetch(`/projects/${projectId}/specs`, { method: 'POST', body: form }, true)
    },
    onSuccess: (res: any) => {
      queryClient.invalidateQueries({ queryKey: ['specs', projectId] })
      queryClient.invalidateQueries({ queryKey: ['items'] })
      setFiles(null)
      const stats = res.stats
        ? `items ${res.stats.items}, sections ${res.stats.sections}, cont ${res.stats.continuations}`
        : ''
      push(`Импорт завершен. ${stats}`, 'success')
    },
    onError: (err: any) => push(err.message || 'Ошибка импорта', 'error')
  })

  const sendReport = useMutation({
    mutationFn: () => apiFetch(`/projects/${projectId}/send-report`, { method: 'POST' }, true),
    onSuccess: () => push('Отчет отправлен', 'success'),
    onError: (err: any) => push(err.message || 'Ошибка отправки', 'error')
  })

  const sendApproval = useMutation({
    mutationFn: () => apiFetch(`/projects/${projectId}/send-approval`, { method: 'POST' }, true),
    onSuccess: (res: any) => push(`Согласование отправлено. Token: ${res.token}`, 'success'),
    onError: (err: any) => push(err.message || 'Ошибка согласования', 'error')
  })

  const deleteProject = useMutation({
    mutationFn: () => apiFetch(`/projects/${projectId}`, { method: 'DELETE' }, true),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['projects'] })
      setProjectId(null)
      setDeleteOpen(false)
      push('Проект удален', 'success')
    },
    onError: (err: any) => push(err.message || 'Ошибка удаления', 'error')
  })

  const exportQuote = async () => {
    if (!projectId) return
    try {
      const res = await apiFetch(`/projects/${projectId}/export-quote`, {}, true)
      if (!(res instanceof Response)) return
      const blob = await res.blob()
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.setAttribute('download', `KP_${projectId}.xlsx`)
      link.click()
      URL.revokeObjectURL(url)
    } catch (err: any) {
      push(err.message || 'Ошибка экспорта', 'error')
    }
  }

  return (
    <div className="grid gap-6 lg:grid-cols-[1.2fr_0.8fr]">
      <section className="glass grid-card p-6">
        <div className="mb-4 flex items-center justify-between">
          <div>
            <h2 className="text-lg font-semibold">Проекты</h2>
            <p className="text-sm text-slate-500">Создавайте проекты и привязывайте спецификации</p>
          </div>
          <Button tone="accent" onClick={() => setCreateOpen(true)}>
            Создать проект
          </Button>
        </div>
        {isLoading ? (
          <div className="space-y-3">
            <Skeleton className="h-12" />
            <Skeleton className="h-12" />
            <Skeleton className="h-12" />
          </div>
        ) : (
          <div className="space-y-3">
            {projects.map((project) => (
              <button
                key={project.project_id}
                onClick={() => setProjectId(project.project_id)}
                className={`flex w-full items-center justify-between rounded-2xl border px-4 py-3 text-left transition ${
                  project.project_id === projectId
                    ? 'border-ink bg-ink text-white'
                    : 'border-slate-200 bg-white hover:border-slate-300'
                }`}
              >
                <div>
                  <div className="font-semibold">{project.project_name}</div>
                  <div className={`text-xs ${project.project_id === projectId ? 'text-white/70' : 'text-slate-500'}`}>
                    {project.created_at}
                  </div>
                </div>
                <Badge tone="info">{project.project_id.slice(0, 6)}</Badge>
              </button>
            ))}
          </div>
        )}
      </section>

      <section className="glass grid-card p-6">
        {selected ? (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="text-lg font-semibold">{selected.project_name}</h2>
                <p className="text-sm text-slate-500">Спецификации внутри проекта</p>
              </div>
              <Button tone="ghost" onClick={() => setDeleteOpen(true)}>
                Удалить проект
              </Button>
            </div>

            <div className="grid gap-3 rounded-2xl border border-slate-200 bg-slate-50 p-4">
              <div className="flex flex-wrap gap-2">
                <Button onClick={() => sendReport.mutate()} disabled={!projectId}>
                  Отправить отчет
                </Button>
                <Button tone="accent" onClick={() => sendApproval.mutate()} disabled={!projectId}>
                  Отправить на согласование
                </Button>
                <Button tone="light" onClick={exportQuote} disabled={!projectId}>
                  Сформировать КП
                </Button>
              </div>
            </div>

            <div className="space-y-3">
              <div className="text-sm font-semibold">Загрузить спецификацию</div>
              <input type="file" multiple onChange={(e) => setFiles(e.target.files)} />
              <Button onClick={() => uploadSpec.mutate()}>
                {uploadSpec.isPending ? 'Импорт...' : 'Загрузить'}
              </Button>
            </div>

            <div className="space-y-2">
              <div className="text-sm font-semibold">Спецификации</div>
              {specs.length === 0 ? (
                <div className="rounded-2xl border border-dashed border-slate-300 p-4 text-sm text-slate-500">
                  Пока нет загруженных спецификаций
                </div>
              ) : (
                <div className="space-y-2">
                  {specs.map((spec) => (
                    <div key={spec.spec_id} className="rounded-2xl border border-slate-200 bg-white p-3">
                      <div className="text-sm font-semibold">{spec.spec_name}</div>
                      <div className="text-xs text-slate-500">{spec.source_file}</div>
                      <div className="text-xs text-slate-400">{spec.imported_at}</div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        ) : (
          <div className="rounded-2xl border border-dashed border-slate-300 p-8 text-center text-slate-500">
            Выберите проект или создайте новый
          </div>
        )}
      </section>

      <Modal open={createOpen} onClose={() => setCreateOpen(false)}>
        <div className="space-y-3">
          <h2 className="text-lg font-semibold">Новый проект</h2>
          <Input placeholder="Название проекта" value={projectName} onChange={(e) => setProjectName(e.target.value)} />
          <Input
            placeholder="Emails получателей (через запятую)"
            value={emails}
            onChange={(e) => setEmails(e.target.value)}
          />
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={includeMissing}
              onChange={(e) => setIncludeMissing(e.target.checked)}
            />
            Включать позиции без цены при генерации КП
          </label>
          <Button onClick={() => createProject.mutate()} disabled={!projectName}>
            Создать
          </Button>
        </div>
      </Modal>

      <Modal open={deleteOpen} onClose={() => setDeleteOpen(false)}>
        <div className="space-y-3">
          <h2 className="text-lg font-semibold">Удалить проект?</h2>
          <p className="text-sm text-slate-500">Все позиции, закупка и задачи будут удалены.</p>
          <div className="flex gap-2">
            <Button tone="ghost" onClick={() => setDeleteOpen(false)}>
              Отмена
            </Button>
            <Button tone="accent" onClick={() => deleteProject.mutate()}>
              Удалить
            </Button>
          </div>
        </div>
      </Modal>
    </div>
  )
}
