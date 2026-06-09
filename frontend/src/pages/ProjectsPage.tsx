import React, { useEffect, useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { apiFetch } from '../lib/api'
import { useProject } from '../lib/useProject'
import { Button } from '../components/Button'
import { Input } from '../components/Input'
import { Badge } from '../components/Badge'
import { Skeleton } from '../components/Skeleton'
import { Modal } from '../components/Modal'
import { useToast } from '../lib/useToast'

const formatSystemLabel = (unz?: string, name?: string) => {
  const safeName = String(name || '').trim()
  if (safeName) return safeName
  const text = String(unz || '').trim()
  if (!text) return ''
  if (text.includes('—')) {
    const parts = text.split('—').map((p) => p.trim()).filter(Boolean)
    if (parts.length > 1) return parts[parts.length - 1]
  }
  if (text.includes(' - ')) {
    const parts = text.split(' - ').map((p) => p.trim()).filter(Boolean)
    if (parts.length > 1) return parts[parts.length - 1]
  }
  return text
}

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

  const [projectName, setProjectName] = useState('')
  const [emails, setEmails] = useState('')
  const [includeMissing, setIncludeMissing] = useState(false)
  const [files, setFiles] = useState<FileList | null>(null)
  const [createOpen, setCreateOpen] = useState(false)
  const [deleteOpen, setDeleteOpen] = useState(false)
  const [renameOpen, setRenameOpen] = useState(false)
  const [renameValue, setRenameValue] = useState('')
  const [specDeleteOpen, setSpecDeleteOpen] = useState(false)
  const [specEditOpen, setSpecEditOpen] = useState(false)
  const [selectedSpec, setSelectedSpec] = useState<any | null>(null)
  const [specName, setSpecName] = useState('')
  const [specSystemUnz, setSpecSystemUnz] = useState('')
  const [kpSpecId, setKpSpecId] = useState('')
  const [kpMode, setKpMode] = useState<'with_price' | 'without_price'>('with_price')
  const [kpRows, setKpRows] = useState<any[]>([])
  const [kpRowsOriginal, setKpRowsOriginal] = useState<any[]>([])
  const [kpPersist, setKpPersist] = useState(false)
  const [previewOpen, setPreviewOpen] = useState(false)
  const [kpSystemName, setKpSystemName] = useState('')
  const [kpAddress, setKpAddress] = useState('')

  const { data: specsData } = useQuery({
    queryKey: ['specs', projectId],
    queryFn: () => apiFetch(`/projects/${projectId}/specs?include_archived=1`),
    enabled: Boolean(projectId)
  })
  const specs = (specsData || []) as any[]
  const activeSpecs = specs.filter((s) => !String(s.archived_at || '').trim())
  const archivedSpecs = specs.filter((s) => String(s.archived_at || '').trim())

  const { data: systemsData } = useQuery({
    queryKey: ['reference-systems'],
    queryFn: () => apiFetch('/reference/systems')
  })
  const systems = (systemsData || []) as any[]

  const previewMutation = useMutation({
    mutationFn: (mode: 'with_price' | 'without_price') =>
      apiFetch(
        `/projects/${projectId}/kp/preview`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ spec_id: kpSpecId, mode, system_name: kpSystemName, address: kpAddress })
        },
        true
      )
  })

  useEffect(() => {
    if (!selected) return
    setKpSpecId('')
    setKpMode('with_price')
    setKpRows([])
    setKpRowsOriginal([])
    setKpPersist(false)
    setKpSystemName('')
    setKpAddress('')
    setSpecSystemUnz('')
  }, [selected?.project_id])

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
      if (!specSystemUnz) throw new Error('\u0412\u044b\u0431\u0435\u0440\u0438\u0442\u0435 \u0441\u0438\u0441\u0442\u0435\u043c\u0443')
      const form = new FormData()
      form.append('system_unz', specSystemUnz)
      Array.from(files).forEach((file) => form.append('files', file))
      return apiFetch(`/projects/${projectId}/specs`, { method: 'POST', body: form }, true)
    },
    onSuccess: (res: any) => {
      queryClient.invalidateQueries({ queryKey: ['specs', projectId] })
      queryClient.invalidateQueries({ queryKey: ['items'] })
      setFiles(null)
      setSpecSystemUnz('')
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

  const exportKp = async () => {
    if (!projectId) return
    if (!kpSpecId) {
      push('Выберите спецификацию для КП', 'error')
      return
    }
    try {
      const res = await apiFetch(
        `/projects/${projectId}/kp/export`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            spec_id: kpSpecId,
            mode: kpMode,
            rows: kpRows,
            persist: kpPersist,
            system_name: kpSystemName,
            address: kpAddress
          })
        },
        true
      )
      if (!(res instanceof Response)) return
      const blob = await res.blob()
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.setAttribute('download', `KP_${projectId}.xlsx`)
      link.click()
      URL.revokeObjectURL(url)
      setPreviewOpen(false)
    } catch (err: any) {
      push(err.message || 'Ошибка экспорта', 'error')
    }
  }

  const openPreview = async (mode: 'with_price' | 'without_price') => {
    if (!kpSpecId) {
      push('Выберите спецификацию для КП', 'error')
      return
    }
    try {
      setKpMode(mode)
      const res: any = await previewMutation.mutateAsync(mode)
      const nextRows = (res?.rows || []).map((r: any) => ({ ...r }))
      setKpRows(nextRows)
      setKpRowsOriginal(nextRows.map((r: any) => ({ ...r })))
      setPreviewOpen(true)
    } catch (err: any) {
      push(err.message || 'Ошибка предпросмотра', 'error')
    }
  }

  const changePreviewMode = async (mode: 'with_price' | 'without_price') => {
    if (!previewOpen) return
    try {
      setKpMode(mode)
      const res: any = await previewMutation.mutateAsync(mode)
      const nextRows = (res?.rows || []).map((r: any) => ({ ...r }))
      setKpRows(nextRows)
      setKpRowsOriginal(nextRows.map((r: any) => ({ ...r })))
    } catch (err: any) {
      push(err.message || 'Ошибка предпросмотра', 'error')
    }
  }

  const updateRow = (index: number, field: string, value: any) => {
    setKpRows((prev) => prev.map((row, i) => (i === index ? { ...row, [field]: value } : row)))
  }

  const resetRow = (index: number) => {
    const original = kpRowsOriginal[index]
    if (!original) return
    setKpRows((prev) => prev.map((row, i) => (i === index ? { ...original } : row)))
  }

  const resetAll = () => {
    setKpRows(kpRowsOriginal.map((r) => ({ ...r })))
  }

  const isDirty = (index: number, field: string, value: any) => {
    const original = kpRowsOriginal[index]
    const origVal = original ? original[field] : undefined
    return String(origVal ?? '') !== String(value ?? '')
  }

  const exportDb = async () => {
    try {
      const res = await apiFetch('/export/db', {}, true)
      if (!(res instanceof Response)) return
      const blob = await res.blob()
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.setAttribute('download', 'db.xlsx')
      link.click()
      URL.revokeObjectURL(url)
    } catch (err: any) {
      push(err.message || 'Ошибка экспорта', 'error')
    }
  }

  const renameProject = useMutation({
    mutationFn: () =>
      apiFetch(
        `/projects/${projectId}`,
        { method: 'PATCH', body: new URLSearchParams({ project_name: renameValue }) },
        true
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['projects'] })
      setRenameOpen(false)
      push('Название проекта обновлено', 'success')
    },
    onError: (err: any) => push(err.message || 'Ошибка обновления', 'error')
  })

  const deleteSpec = useMutation({
    mutationFn: () =>
      apiFetch(`/projects/${projectId}/specs/${selectedSpec?.spec_id}`, { method: 'DELETE' }, true),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['specs', projectId] })
      queryClient.invalidateQueries({ queryKey: ['items'] })
      setSpecDeleteOpen(false)
      push('Спецификация удалена', 'success')
    },
    onError: (err: any) => push(err.message || 'Ошибка удаления', 'error')
  })

  const renameSpec = useMutation({
    mutationFn: () =>
      apiFetch(`/specs/${selectedSpec?.spec_id}`, { method: 'PATCH', body: new URLSearchParams({ spec_name: specName }) }, true),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['specs', projectId] })
      setSpecEditOpen(false)
      push('Название спецификации обновлено', 'success')
    },
    onError: (err: any) => push(err.message || 'Ошибка обновления', 'error')
  })

  const archiveSpec = useMutation({
    mutationFn: (specId: string) => apiFetch(`/specs/${specId}/archive`, { method: 'POST' }, true),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['specs', projectId] })
      queryClient.invalidateQueries({ queryKey: ['items'] })
      push('Спецификация перенесена в архив', 'success')
    },
    onError: (err: any) => push(err.message || 'Ошибка архивации', 'error')
  })

  const restoreSpec = useMutation({
    mutationFn: (specId: string) => apiFetch(`/specs/${specId}/restore`, { method: 'POST' }, true),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['specs', projectId] })
      queryClient.invalidateQueries({ queryKey: ['items'] })
      push('Спецификация восстановлена', 'success')
    },
    onError: (err: any) => push(err.message || 'Ошибка восстановления', 'error')
  })

  return (
    <div className="grid gap-6 lg:grid-cols-[1.05fr_0.95fr]">
      <section className="glass grid-card p-6">
        <div className="mb-5 flex flex-wrap items-start justify-between gap-4">
          <div>
            <h2 className="text-lg font-semibold">Проекты</h2>
            <p className="text-sm text-slate-500">Создавайте проекты и привязывайте спецификации</p>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button tone="ghost" onClick={exportDb}>
              Скачать базу (Excel)
            </Button>
            <Button tone="accent" onClick={() => setCreateOpen(true)}>
              Создать проект
            </Button>
          </div>
        </div>
        <div className="mb-3 flex items-center gap-2 text-xs text-slate-500">
          <Badge tone="info">{projects.length}</Badge>
          <span>проекта</span>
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
                <div className="space-y-1">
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
                <Button tone="light" onClick={() => openPreview('with_price')} disabled={!projectId}>
                  Сформировать КП
                </Button>
                <Button tone="ghost" onClick={() => {
                  setRenameValue(selected.project_name || '')
                  setRenameOpen(true)
                }}>
                  Переименовать проект
                </Button>
              </div>
            <div className="space-y-2">
              <div className="text-xs font-semibold text-slate-500">Спецификация для КП</div>
              <select
                className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm"
                value={kpSpecId}
                onChange={(e) => setKpSpecId(e.target.value)}
              >
                <option value="">Выберите спецификацию</option>
                {activeSpecs.map((s) => (
                  <option key={s.spec_id} value={s.spec_id}>
                    {s.spec_name}
                  </option>
                ))}
              </select>
            </div>
          </div>

            <div className="space-y-3">
              <div className="text-sm font-semibold">Загрузить спецификацию</div>
              <div className="space-y-2">
                <div className="text-xs font-semibold text-slate-500">{'\u0421\u0438\u0441\u0442\u0435\u043c\u0430'}</div>
                <select className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm" value={specSystemUnz} onChange={(e) => setSpecSystemUnz(e.target.value)}>
                  <option value="">{'\u0412\u044b\u0431\u0435\u0440\u0438\u0442\u0435 \u0441\u0438\u0441\u0442\u0435\u043c\u0443'}</option>
                  {systems.map((s) => (
                    <option key={s.id || s.system_id || s.unz} value={s.unz}>
                      {formatSystemLabel(s.unz, s.name)}
                    </option>
                  ))}
                </select>
              </div>
              <input type="file" accept=".xlsx,.xlsm,.pdf" multiple onChange={(e) => setFiles(e.target.files)} />
              <Button onClick={() => uploadSpec.mutate()}>
                {uploadSpec.isPending ? 'Импорт...' : 'Загрузить'}
              </Button>
            </div>

            <div className="space-y-2">
              <div className="text-sm font-semibold">Спецификации</div>
              {activeSpecs.length === 0 ? (
                <div className="rounded-2xl border border-dashed border-slate-300 p-4 text-sm text-slate-500">
                  Пока нет загруженных спецификаций
                </div>
              ) : (
                <div className="space-y-2">
                  {activeSpecs.map((spec) => (
                    <div key={spec.spec_id} className="rounded-2xl border border-slate-200 bg-white p-3">
                      <div className="flex items-start justify-between gap-2">
                        <div>
                          <div className="text-sm font-semibold">{spec.spec_name}</div>
                          <div className="text-xs text-slate-500">{spec.source_file}</div>
                          <div className="text-xs text-slate-400">{spec.imported_at}</div>
                        </div>
                        <div className="flex flex-col gap-2">
                          <Button
                            tone="ghost"
                            onClick={() => {
                              setSelectedSpec(spec)
                              setSpecName(spec.spec_name || '')
                              setSpecEditOpen(true)
                            }}
                          >
                            Редактировать
                          </Button>
                          <Button
                            tone="light"
                            onClick={() => archiveSpec.mutate(spec.spec_id)}
                          >
                            Перенести в архив
                          </Button>
                          <Button
                            tone="ghost"
                            onClick={() => {
                              setSelectedSpec(spec)
                              setSpecDeleteOpen(true)
                            }}
                          >
                            Удалить
                          </Button>
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="space-y-2">
              <div className="text-sm font-semibold">Архив спецификаций</div>
              {archivedSpecs.length === 0 ? (
                <div className="rounded-2xl border border-dashed border-slate-300 p-4 text-sm text-slate-500">
                  Архив пуст
                </div>
              ) : (
                <div className="space-y-2">
                  {archivedSpecs.map((spec) => (
                    <div key={spec.spec_id} className="rounded-2xl border border-slate-200 bg-white p-3">
                      <div className="flex items-start justify-between gap-2">
                        <div>
                          <div className="text-sm font-semibold">{spec.spec_name}</div>
                          <div className="text-xs text-slate-500">{spec.source_file}</div>
                          <div className="text-xs text-slate-400">
                            Архивировано: {spec.archived_at || '—'}
                          </div>
                        </div>
                        <div className="flex flex-col gap-2">
                          <Button
                            tone="accent"
                            onClick={() => restoreSpec.mutate(spec.spec_id)}
                          >
                            Разархивировать
                          </Button>
                        </div>
                      </div>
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

      <Modal open={renameOpen} onClose={() => setRenameOpen(false)}>
        <div className="space-y-3">
          <h2 className="text-lg font-semibold">Переименовать проект</h2>
          <Input value={renameValue} onChange={(e) => setRenameValue(e.target.value)} placeholder="Новое название" />
          <Button onClick={() => renameProject.mutate()} disabled={!renameValue}>
            Сохранить
          </Button>
        </div>
      </Modal>

      <Modal open={specEditOpen} onClose={() => setSpecEditOpen(false)}>
        <div className="space-y-3">
          <h2 className="text-lg font-semibold">Переименовать спецификацию</h2>
          <Input value={specName} onChange={(e) => setSpecName(e.target.value)} placeholder="Новое название" />
          <Button onClick={() => renameSpec.mutate()} disabled={!specName}>
            Сохранить
          </Button>
        </div>
      </Modal>

      <Modal open={specDeleteOpen} onClose={() => setSpecDeleteOpen(false)}>
        <div className="space-y-3 h-full flex flex-col">
          <h2 className="text-lg font-semibold">Удалить спецификацию?</h2>
          <p className="text-sm text-slate-500">Все позиции этой спецификации будут удалены.</p>
          <div className="flex gap-2">
            <Button tone="ghost" onClick={() => setSpecDeleteOpen(false)}>
              Отмена
            </Button>
            <Button tone="accent" onClick={() => deleteSpec.mutate()}>
              Удалить
            </Button>
          </div>
        </div>
      </Modal>

      <Modal
        open={previewOpen}
        onClose={() => setPreviewOpen(false)}
        className="w-[100vw] h-[98vh] max-w-none rounded-none"
      >
        <div className="space-y-3">
          <div>
            <h2 className="text-lg font-semibold">Предпросмотр КП</h2>
            <div className="text-xs text-slate-500">
              Спецификация: {specs.find((s) => s.spec_id === kpSpecId)?.spec_name || '—'}
            </div>
            {(kpSystemName || kpAddress) && (
              <div className="text-xs text-slate-500">
                Система: {kpSystemName || '—'} · Адрес: {kpAddress || '—'}
              </div>
            )}
          </div>
          <div className="flex flex-wrap items-center justify-between gap-3 text-sm text-slate-500">
            <div className="flex items-center gap-2">
              <span>Режим:</span>
              <select
                className="rounded-full border border-slate-200 bg-white px-3 py-1 text-xs font-semibold"
                value={kpMode}
                onChange={(e) => changePreviewMode(e.target.value as 'with_price' | 'without_price')}
              >
                <option value="with_price">С ценами</option>
                <option value="without_price">Без цены</option>
              </select>
            </div>
            <Button tone="ghost" onClick={resetAll} disabled={!kpRows.length}>
              Сбросить все изменения
            </Button>
          </div>
          <div className="grid gap-3 md:grid-cols-2">
            <div className="space-y-1">
              <div className="text-xs font-semibold text-slate-500">Система</div>
              <Input
                placeholder="Название системы"
                value={kpSystemName}
                onChange={(e) => setKpSystemName(e.target.value)}
              />
            </div>
            <div className="space-y-1">
              <div className="text-xs font-semibold text-slate-500">Адрес</div>
              <Input
                placeholder="Большой адрес"
                value={kpAddress}
                onChange={(e) => setKpAddress(e.target.value)}
              />
            </div>
          </div>
          <div className="rounded-2xl border border-slate-200 bg-white p-3 flex-1 min-h-0">
            {kpRows.length ? (
              <div className="h-full overflow-auto">
                <table className="w-full text-sm">
                  <thead className="text-xs text-slate-500">
                    <tr>
                      <th className="py-2 text-left">№</th>
                      <th className="py-2 text-left">Наименование</th>
                      <th className="py-2 text-left">Тип/марка</th>
                      <th className="py-2 text-left">Код</th>
                      <th className="py-2 text-left">Производитель</th>
                      <th className="py-2 text-left">Ед.</th>
                      <th className="py-2 text-left">Кол-во</th>
                      <th className="py-2 text-left">Цена</th>
                      <th className="py-2 text-left">Примечание</th>
                      <th className="py-2 text-left"></th>
                    </tr>
                  </thead>
                  <tbody>
                    {kpRows.map((row: any, idx: number) => (
                      <tr key={row.row_id || idx} className="border-t">
                        <td className="py-2">{row.seq ?? idx + 1}</td>
                        <td className={`py-2 ${isDirty(idx, 'name', row.name) ? 'bg-amber-50' : ''}`}>
                          <Input value={row.name || ''} onChange={(e) => updateRow(idx, 'name', e.target.value)} />
                        </td>
                        <td className={`py-2 ${isDirty(idx, 'type_mark', row.type_mark) ? 'bg-amber-50' : ''}`}>
                          <Input value={row.type_mark || ''} onChange={(e) => updateRow(idx, 'type_mark', e.target.value)} />
                        </td>
                        <td className={`py-2 ${isDirty(idx, 'code', row.code) ? 'bg-amber-50' : ''}`}>
                          <Input value={row.code || ''} onChange={(e) => updateRow(idx, 'code', e.target.value)} />
                        </td>
                        <td className={`py-2 ${isDirty(idx, 'manufacturer', row.manufacturer) ? 'bg-amber-50' : ''}`}>
                          <Input value={row.manufacturer || ''} onChange={(e) => updateRow(idx, 'manufacturer', e.target.value)} />
                        </td>
                        <td className={`py-2 ${isDirty(idx, 'unit', row.unit) ? 'bg-amber-50' : ''}`}>
                          <Input value={row.unit || ''} onChange={(e) => updateRow(idx, 'unit', e.target.value)} />
                        </td>
                        <td className={`py-2 ${isDirty(idx, 'qty', row.qty) ? 'bg-amber-50' : ''}`}>
                          <Input
                            value={row.qty ?? ''}
                            onChange={(e) => updateRow(idx, 'qty', e.target.value)}
                          />
                        </td>
                        <td className={`py-2 ${isDirty(idx, 'price', row.price) ? 'bg-amber-50' : ''}`}>
                          <Input
                            value={row.price ?? ''}
                            disabled={kpMode === 'without_price'}
                            onChange={(e) => updateRow(idx, 'price', e.target.value)}
                          />
                        </td>
                        <td className={`py-2 ${isDirty(idx, 'note', row.note) ? 'bg-amber-50' : ''}`}>
                          <Input value={row.note || ''} onChange={(e) => updateRow(idx, 'note', e.target.value)} />
                        </td>
                        <td className="py-2">
                          <Button tone="ghost" onClick={() => resetRow(idx)}>
                            Сбросить
                          </Button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <div className="text-sm text-slate-500">Нет данных для предпросмотра</div>
            )}
          </div>
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={kpPersist}
              onChange={(e) => setKpPersist(e.target.checked)}
            />
            Сохранить правки в базу
          </label>
          <div className="flex gap-2">
            <Button tone="ghost" onClick={() => setPreviewOpen(false)}>
              Закрыть
            </Button>
            <Button tone="accent" onClick={() => exportKp()}>
              Скачать КП
            </Button>
          </div>
        </div>
      </Modal>
    </div>
  )
}
