import React, { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { apiFetch } from '../lib/api'
import { useProject } from '../lib/useProject'
import { Input } from '../components/Input'
import { Button } from '../components/Button'
import { Badge } from '../components/Badge'
import { Skeleton } from '../components/Skeleton'
import { useToast } from '../lib/useToast'

type DraftSpecItem = {
  source: 'spec'
  source_item_id: string
  name: string
  type_mark?: string
  code?: string
  manufacturer?: string
  article?: string
  unit?: string
  qty_request: string
  note_request: string
}

type DraftManualItem = {
  id: string
  source: 'manual'
  name: string
  type_mark?: string
  code?: string
  manufacturer?: string
  article?: string
  unit?: string
  qty_request: string
  note_request: string
}

const parseQty = (value: string) => {
  const num = Number(String(value || '').replace(',', '.'))
  return Number.isFinite(num) ? num : NaN
}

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

const formatDateTime = (value?: string) => {
  if (!value) return '—'
  const raw = String(value).trim()
  if (!raw) return '—'
  const hasTz = /[zZ]|[+-]\d{2}:?\d{2}$/.test(raw)
  const dt = new Date(hasTz ? raw : `${raw}Z`)
  if (Number.isNaN(dt.getTime())) return raw
  return dt.toLocaleString('ru-RU')
}

type RequestBaseRow = {
  key: string
  pos: string
  name: string
  type_mark?: string
  code?: string
  vendor?: string
  manufacturer?: string
  article?: string
  unit?: string
  note?: string
  is_section?: boolean
  spec_qty: number
  requested_qty: number
  purchased_qty: number
  not_purchased_qty?: number
}

export const ProcurementPage: React.FC = () => {
  const { projectId, setProjectId } = useProject()
  const { push } = useToast()
  const queryClient = useQueryClient()
  const [view, setView] = useState<'spec' | 'manual' | 'registry' | 'base'>('spec')
  const [authorId, setAuthorId] = useState('')
  const [systemUnz, setSystemUnz] = useState('')
  const [priority, setPriority] = useState('Средний')
  const priorityOptions = ['Критичный', 'Высокий', 'Средний', 'Низкий']

  const [specProjectId, setSpecProjectId] = useState<string>('')
  const [specId, setSpecId] = useState<string>('')
  const [specSearch, setSpecSearch] = useState('')
  const [specOffset, setSpecOffset] = useState(0)
  const specLimit = 10000
  const baseLimit = 200
  const [specItems, setSpecItems] = useState<any[]>([])
  const [specSelected, setSpecSelected] = useState<Record<string, DraftSpecItem>>({})
  const [selectAllLoading, setSelectAllLoading] = useState(false)
  const [specDraftReady, setSpecDraftReady] = useState(false)
  const [specSent, setSpecSent] = useState<{ unz: string; download_url: string } | null>(null)

  const [manualRows, setManualRows] = useState<DraftManualItem[]>([])
  const [manualDraftReady, setManualDraftReady] = useState(false)
  const [manualSent, setManualSent] = useState<{ unz: string; download_url: string } | null>(null)

  const [registrySearch, setRegistrySearch] = useState('')
  const [registryProject, setRegistryProject] = useState('')
  const [registryType, setRegistryType] = useState('')
  const [registrySystem, setRegistrySystem] = useState('')
  const [registryFrom, setRegistryFrom] = useState('')
  const [registryTo, setRegistryTo] = useState('')
  const [registryPage, setRegistryPage] = useState(1)
  const registryPageSize = 12

  const [baseProjectId, setBaseProjectId] = useState<string>('')
  const [baseSpecId, setBaseSpecId] = useState<string>('')
  const [baseSystemUnz, setBaseSystemUnz] = useState<string>('')
  const [baseSearch, setBaseSearch] = useState('')
  const [baseOffset, setBaseOffset] = useState(0)
  const [baseItems, setBaseItems] = useState<RequestBaseRow[]>([])
  const [baseRequestType, setBaseRequestType] = useState('')


  const { data: projectsData } = useQuery({
    queryKey: ['projects'],
    queryFn: () => apiFetch('/projects'),
    enabled: view !== 'menu'
  })
  const projects = (projectsData || []) as any[]

  const { data: meData } = useQuery({
    queryKey: ['me'],
    queryFn: () => apiFetch('/auth/me')
  })
  const currentUser = meData?.user || null

  const { data: authorsData } = useQuery({
    queryKey: ['procurement-authors'],
    queryFn: () => apiFetch('/reference/procurement-responsibles')
  })
  const authors = (authorsData || []) as any[]

  const { data: systemsData } = useQuery({
    queryKey: ['systems'],
    queryFn: () => apiFetch('/reference/systems')
  })
  const systems = (systemsData || []) as any[]

  useEffect(() => {
    if (projectId) setSpecProjectId(projectId)
  }, [projectId])

  const { data: specsData } = useQuery({
    queryKey: ['specs', specProjectId],
    queryFn: () => apiFetch(`/projects/${specProjectId}/specs`),
    enabled: Boolean(specProjectId) && view === 'spec'
  })
  const specs = (specsData || []) as any[]
  const selectedAuthor = authors.find((u) => String(u.id) === String(authorId))
  const authorPhone = String(selectedAuthor?.phone || '').trim()
  const assignedByName = String(selectedAuthor?.full_name || '').trim()
  const metaValid = Boolean(authorId && authorPhone && systemUnz && priority)

  useEffect(() => {
    if (authorId || !authors.length) return
    const currentId = String(currentUser?.id || '').trim()
    const currentName = String(currentUser?.full_name || '').trim()
    const match =
      authors.find((u) => String(u.id) === currentId) ||
      authors.find((u) => String(u.full_name || '').trim() === currentName)
    if (match) setAuthorId(String(match.id))
  }, [authorId, authors, currentUser])

  useEffect(() => {
    if (systemUnz || !specId) return
    const match = specs.find((s) => s.spec_id === specId)
    if (match?.system_unz) setSystemUnz(String(match.system_unz))
  }, [specId, specs, systemUnz])

  const { data: baseSpecsData } = useQuery({
    queryKey: ['base-specs', baseProjectId],
    queryFn: () => apiFetch(`/projects/${baseProjectId}/specs`),
    enabled: Boolean(baseProjectId) && view === 'base'
  })
  const baseSpecs = (baseSpecsData || []) as any[]
  const baseProject = projects.find((p) => p.project_id === baseProjectId)
  const baseSpec = baseSpecs.find((s) => s.spec_id === baseSpecId)

  const { data: itemsData, isLoading: itemsLoading, isFetching: itemsFetching } = useQuery({
    queryKey: ['request-items', specProjectId, specId, specSearch, specOffset],
    queryFn: () =>
      apiFetch(
        `/items?project_id=${specProjectId || ''}&spec_id=${specId || ''}&q=${encodeURIComponent(
          specSearch
        )}&limit=${specLimit}&offset=${specOffset}`
      ),
    enabled: view === 'spec'
  })

  useEffect(() => {
    if (!itemsData?.items) return
    setSpecItems((prev) => (specOffset === 0 ? itemsData.items : [...prev, ...itemsData.items]))
  }, [itemsData])

  useEffect(() => {
    setSpecOffset(0)
    setSpecItems([])
    setSpecSelected({})
    setSpecDraftReady(false)
    setSpecSent(null)
  }, [specProjectId, specId, specSearch])

  const { data: baseData, isLoading: baseLoading } = useQuery({
    queryKey: ['request-base', baseProjectId, baseSpecId, baseSystemUnz, baseSearch, baseRequestType, baseOffset],
    queryFn: () =>
      apiFetch(
        `/request-base?project_id=${baseProjectId || ''}&spec_id=${baseSpecId || ''}&q=${encodeURIComponent(
          baseSearch
        )}&request_type=${baseRequestType || ''}&system_unz=${encodeURIComponent(
          baseSystemUnz || ''
        )}&limit=${baseLimit}&offset=${baseOffset}`,
        {},
        true
      ),
    enabled: view === 'base'
  })

  useEffect(() => {
    if (!baseData?.items) return
    setBaseItems((prev) => (baseOffset === 0 ? baseData.items : [...prev, ...baseData.items]))
  }, [baseData])

  useEffect(() => {
    setBaseOffset(0)
    setBaseItems([])
  }, [baseProjectId, baseSpecId, baseSystemUnz, baseSearch, baseRequestType])

  const isSelectableSpecItem = (item: any) => {
    const qty = Number(item?.qty || 0)
    if (!Number.isFinite(qty) || qty <= 0) return false
    const isSection =
      Boolean(item?.is_section) ||
      (!item?.unit &&
        !item?.code &&
        !item?.vendor &&
        !item?.manufacturer &&
        !item?.article &&
        !item?.type_mark &&
        !item?.note)
    return !isSection
  }

  const toggleSpecItem = (item: any, checked: boolean) => {
    if (!isSelectableSpecItem(item)) return
    setSpecSelected((prev) => {
      const next = { ...prev }
      if (checked) {
        const defaultQty =
          item?.qty === null || item?.qty === undefined || item?.qty === '' ? '' : String(item.qty)
        next[item.item_id] = {
          source: 'spec',
          source_item_id: item.item_id,
          name: item.name || '',
          type_mark: item.type_mark || '',
          code: item.code || '',
          manufacturer: item.manufacturer || '',
          article: item.article || '',
          unit: item.unit || '',
          qty_request: defaultQty,
          note_request: '-'
        }
      } else {
        delete next[item.item_id]
      }
      return next
    })
  }

  const selectAllSpecItems = async () => {
    if (!specProjectId) return
    setSelectAllLoading(true)
    try {
      const res: any = await apiFetch(
        `/items?project_id=${specProjectId || ''}&spec_id=${specId || ''}&q=${encodeURIComponent(
          specSearch
        )}&limit=10000&offset=0`,
        {},
        true
      )
      const allItems = (res?.items || []) as any[]
      setSpecSelected((prev) => {
        const next = { ...prev }
        for (const item of allItems) {
          if (!isSelectableSpecItem(item)) continue
          if (!next[item.item_id]) {
            const defaultQty =
              item?.qty === null || item?.qty === undefined || item?.qty === '' ? '' : String(item.qty)
            next[item.item_id] = {
              source: 'spec',
              source_item_id: item.item_id,
              name: item.name || '',
              type_mark: item.type_mark || '',
              code: item.code || '',
              manufacturer: item.manufacturer || '',
              article: item.article || '',
              unit: item.unit || '',
              qty_request: defaultQty,
              note_request: '-'
            }
          }
        }
        return next
      })
    } finally {
      setSelectAllLoading(false)
    }
  }

  const specDraftItems = Object.values(specSelected)
  const specValid =
    metaValid &&
    specDraftItems.length > 0 &&
    specDraftItems.every((row) => parseQty(row.qty_request) > 0 && row.note_request.trim())
  const isSpecRowValid = (row: DraftSpecItem) => parseQty(row.qty_request) > 0 && row.note_request.trim()

  useEffect(() => {
    if (!specValid) setSpecDraftReady(false)
  }, [specValid])

  const manualMetaValid = metaValid && Boolean(projectId)
  const manualValid =
    manualMetaValid &&
    manualRows.length > 0 &&
    manualRows.every((row) => row.name.trim() && parseQty(row.qty_request) > 0 && row.note_request.trim())
  const isManualRowValid = (row: DraftManualItem) =>
    row.name.trim() && parseQty(row.qty_request) > 0 && row.note_request.trim()

  useEffect(() => {
    if (!manualValid) setManualDraftReady(false)
  }, [manualValid])

  const sendRequest = useMutation({
    mutationFn: (payload: any) =>
      apiFetch(
        '/requests/send',
        { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) },
        true
      ),
    onSuccess: (res: any) => {
      queryClient.invalidateQueries({ queryKey: ['requests'] })
      queryClient.invalidateQueries({ queryKey: ['request-base'] })
      push('Заявка отправлена', 'success')
      return res
    },
    onError: (err: any) => push(err.message || 'Ошибка отправки заявки', 'error')
  })

  const downloadRequest = async (unz: string) => {
    try {
      const res = await apiFetch(`/requests/${unz}/download`, {}, true)
      if (!(res instanceof Response)) return
      const blob = await res.blob()
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.setAttribute('download', `REQUEST_${unz}.xlsx`)
      link.click()
      URL.revokeObjectURL(url)
    } catch (err: any) {
      push(err.message || 'Ошибка загрузки', 'error')
    }
  }

  const downloadBase = async (
    params: { projectId?: string; specId?: string; q?: string; requestType?: string; systemUnz?: string },
    fallback: string
  ) => {
    try {
      const search = new URLSearchParams()
      if (params.projectId) search.set('project_id', params.projectId)
      if (params.specId) search.set('spec_id', params.specId)
      if (params.q) search.set('q', params.q)
      if (params.requestType) search.set('request_type', params.requestType)
      if (params.systemUnz) search.set('system_unz', params.systemUnz)
      const query = search.toString()
      const res = await apiFetch(`/request-base/export${query ? `?${query}` : ''}`, {}, true)
      if (!(res instanceof Response)) return
      const blob = await res.blob()
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.setAttribute('download', fallback)
      link.click()
      URL.revokeObjectURL(url)
    } catch (err: any) {
      push(err.message || 'РћС€РёР±РєР° Р·Р°РіСЂСѓР·РєРё', 'error')
    }
  }

  const deleteRequest = useMutation({
    mutationFn: (unz: string) => apiFetch(`/requests/${unz}`, { method: 'DELETE' }, true),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['requests'] })
      queryClient.invalidateQueries({ queryKey: ['request-base'] })
      push('Заявка удалена', 'success')
    },
    onError: (err: any) => push(err.message || 'Ошибка удаления заявки', 'error')
  })

  const { data: registryData, isLoading: registryLoading } = useQuery({
    queryKey: [
      'requests',
      registrySearch,
      registryProject,
      registryType,
      registrySystem,
      registryFrom,
      registryTo,
      registryPage
    ],
    queryFn: () =>
      apiFetch(
        `/requests?search_unz=${encodeURIComponent(registrySearch)}&project_id=${registryProject}&type=${registryType}&system_unz=${encodeURIComponent(
          registrySystem
        )}&date_from=${registryFrom}&date_to=${registryTo}&page=${registryPage}&page_size=${registryPageSize}`,
        {},
        true
      ),
    enabled: view === 'registry'
  })

  const registryItems = (registryData?.items || []) as any[]
  const registryTotal = registryData?.total || 0

  useEffect(() => {
    setRegistryPage(1)
  }, [registrySearch, registryProject, registryType, registrySystem, registryFrom, registryTo])

  useEffect(() => {
    if (view === 'registry') {
      setRegistryPage(1)
    }
  }, [view])

  const addManualRow = () => {
    setManualRows((prev) => [
      ...prev,
      {
        id: crypto.randomUUID(),
        source: 'manual',
        name: '',
        type_mark: '',
        code: '',
        manufacturer: '',
        article: '',
        unit: '',
        qty_request: '',
        note_request: ''
      }
    ])
  }

  const authorMissingPhone = Boolean(authorId && !authorPhone)
  const systemRow = systems.find((s) => String(s.unz) === String(systemUnz))
  const systemDisplay = formatSystemLabel(systemUnz, systemRow?.name)
  const isSystemLocked = view === 'spec'
  const metaBlock = (
    <div className="rounded-2xl border border-slate-200 bg-white p-3">
      <div className="grid gap-3 md:grid-cols-4">
        <div className="space-y-1">
          <div className="text-xs font-semibold text-slate-500">Кто создал заявку</div>
          <select
            className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm"
            value={authorId}
            onChange={(e) => setAuthorId(e.target.value)}
          >
            <option value="">Выберите...</option>
            {authors.map((u) => (
              <option key={u.id} value={u.id}>
                {u.full_name}
              </option>
            ))}
          </select>
        </div>
        <div className="space-y-1">
          <div className="text-xs font-semibold text-slate-500">Телефон автора</div>
          <Input value={authorPhone} readOnly className="bg-slate-50" placeholder="+7..." />
        </div>
        <div className="space-y-1">
          <div className="text-xs font-semibold text-slate-500">Система</div>
          {isSystemLocked ? (
            <Input value={systemDisplay} readOnly className="bg-slate-50" placeholder="Система из спецификации" />
          ) : (
            <select
              className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm"
              value={systemUnz}
              onChange={(e) => setSystemUnz(e.target.value)}
            >
              <option value="">Выберите систему</option>
              {systems.map((s) => (
                <option key={s.unz} value={s.unz}>
                  {formatSystemLabel(s.unz, s.name)}
                </option>
              ))}
            </select>
          )}
          {isSystemLocked && (
            <div className="text-[11px] text-slate-500">Система подтягивается из выбранной спецификации.</div>
          )}
        </div>
        <div className="space-y-1">
          <div className="text-xs font-semibold text-slate-500">Приоритет</div>
          <select
            className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm"
            value={priority}
            onChange={(e) => setPriority(e.target.value)}
          >
            {priorityOptions.map((option) => (
              <option key={option} value={option}>
                {option}
              </option>
            ))}
          </select>
        </div>
      </div>
      {(authorMissingPhone || !metaValid) && (
        <div className="mt-2 text-xs text-rose-600">
          {authorMissingPhone
            ? 'У выбранного автора нет телефона.'
            : 'Заполните автора, телефон и систему.'}
        </div>
      )}
    </div>
  )

  return (
    <section className="glass grid-card p-6">
      <div className="mb-6">
        <h2 className="text-lg font-semibold">Закупка</h2>
        <p className="text-sm text-slate-500">Оформление заявок и реестр</p>
      </div>

      <div className="grid gap-3 md:grid-cols-[1fr_1fr_1fr_2fr]">
        <Button tone={view === 'spec' ? 'accent' : 'ghost'} onClick={() => setView('spec')}>
          Оформление заявки на основе спецификации
        </Button>
        <Button
          tone={view === 'manual' ? 'accent' : 'ghost'}
          onClick={() => {
            setView('manual')
            setSpecId('')
            setSpecSearch('')
          }}
        >
          Оформление заявки на основе прочих данных
        </Button>
        <Button tone={view === 'registry' ? 'accent' : 'ghost'} onClick={() => setView('registry')}>
          Реестр заявок
        </Button>
        <div className="flex flex-wrap gap-2">
          <button
            className={`rounded-2xl px-4 py-2 text-sm font-semibold transition ${
              view === 'base' && baseRequestType !== 'manual'
                ? 'bg-amber-400 text-white'
                : 'bg-transparent text-ink hover:bg-slate-100'
            }`}
            onClick={() => {
              setView('base')
              setBaseRequestType('spec')
              setBaseOffset(0)
              setBaseItems([])
            }}
          >
            База заявок (на основе спецификации)
          </button>
          <button
            className={`rounded-2xl px-4 py-2 text-sm font-semibold transition ${
              view === 'base' && baseRequestType === 'manual'
                ? 'bg-amber-400 text-white'
                : 'bg-transparent text-ink hover:bg-slate-100'
            }`}
            onClick={() => {
              setView('base')
              setBaseRequestType('manual')
              setBaseSpecId('')
              setBaseSystemUnz('')
              setBaseOffset(0)
              setBaseItems([])
            }}
          >
            База заявок (на основе прочих данных)
          </button>
        </div>
      </div>

      {view === 'spec' && (
        <div className="mt-6 space-y-6">
          {metaBlock}
          <div className="grid gap-3 md:grid-cols-[1fr_1fr_2fr]">
            <div className="space-y-1">
              <div className="text-xs font-semibold text-slate-500">Проект</div>
              <select
                className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm"
                value={specProjectId}
                onChange={(e) => {
                  const nextProject = e.target.value
                  setSpecProjectId(nextProject)
                  setSpecId('')
                  setSpecOffset(0)
                  setSpecItems([])
                }}
              >
                <option value="">Все проекты</option>
                {projects.map((p) => (
                  <option key={p.project_id} value={p.project_id}>
                    {p.project_name}
                  </option>
                ))}
              </select>
            </div>
            <div className="space-y-1">
              <div className="text-xs font-semibold text-slate-500">Спецификация</div>
              <select
                className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm"
                value={specId}
                onChange={(e) => {
                  setSpecId(e.target.value)
                  setSpecOffset(0)
                  setSpecItems([])
                }}
              >
                <option value="">Все спецификации</option>
                {specs.map((s) => (
                  <option key={s.spec_id} value={s.spec_id}>
                    {s.spec_name}
                  </option>
                ))}
              </select>
            </div>
            <div className="space-y-1">
              <div className="text-xs font-semibold text-slate-500">Поиск</div>
              <Input
                placeholder="Поиск по name/article/manufacturer/code"
                value={specSearch}
                onChange={(e) => setSpecSearch(e.target.value)}
              />
            </div>
          </div>

          <div className="grid gap-6 lg:grid-cols-[1.2fr_0.8fr]">
            <div className="rounded-2xl border border-slate-200 bg-white p-3">
              <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                <div className="text-sm font-semibold">Позиции спецификаций</div>
                <div className="flex flex-wrap gap-2">
                  <Button
                    tone="ghost"
                    onClick={selectAllSpecItems}
                    disabled={itemsLoading || selectAllLoading || !specProjectId}
                  >
                    {selectAllLoading ? 'Выбираю…' : 'Выбрать все'}
                  </Button>
                </div>
              </div>
              {itemsLoading ? (
                <div className="space-y-2">
                  <Skeleton className="h-10" />
                  <Skeleton className="h-10" />
                </div>
              ) : specItems.length === 0 ? (
                <div className="rounded-xl border border-dashed border-slate-200 p-4 text-sm text-slate-500">
                  Нет позиций
                </div>
              ) : (
                <div className="max-h-[420px] overflow-auto">
                  <table className="w-full text-sm">
                    <thead className="text-xs text-slate-500">
                      <tr>
                        <th className="py-2 text-left">№</th>
                        <th className="py-2 text-left">Наименование материала по спецификации</th>
                        <th className="py-2 text-left">Тип, марка</th>
                        <th className="py-2 text-left">Код</th>
                        <th className="py-2 text-left">Завод-изготовитель</th>
                        <th className="py-2 text-left">Ед. изм</th>
                        <th className="py-2 text-left">Количество</th>
                        <th className="py-2 text-left">Примечание</th>
                        <th className="py-2 text-left">Закуплено</th>
                        <th className="py-2 text-left">В закупке</th>
                        <th className="py-2 text-left">Не закуплено</th>
                      </tr>
                    </thead>
                    <tbody>
                      {specItems.map((item) => {
                        const hasQty = Number(item?.qty || 0) > 0
                        const isSection =
                          Boolean(item?.is_section) ||
                          (!hasQty &&
                            !item?.unit &&
                            !item?.code &&
                            !item?.vendor &&
                            !item?.manufacturer &&
                            !item?.article &&
                            !item?.type_mark &&
                            !item?.note)
                        return (
                          <tr
                            key={item.item_id}
                            className={`border-t ${isSection ? 'bg-amber-100 font-semibold' : ''} ${
                              !hasQty && !isSection ? 'text-slate-400' : ''
                            }`}
                          >
                              <td className="py-2">
                                {isSection ? null : (
                                  <div className="flex items-center gap-2">
                                    <input
                                      type="checkbox"
                                      checked={Boolean(specSelected[item.item_id])}
                                      onChange={(e) => toggleSpecItem(item, e.target.checked)}
                                      disabled={!hasQty}
                                    />
                                    <span>{item.pos || '\u2014'}</span>
                                  </div>
                                )}
                              </td>
                              <td className="py-2">{item.name}</td>
                              <td className="py-2">{isSection ? '' : item.type_mark || '\u2014'}</td>
                              <td className="py-2">{isSection ? '' : item.code || item.article || '\u2014'}</td>
                              <td className="py-2">{isSection ? '' : item.manufacturer || item.vendor || '\u2014'}</td>
                              <td className="py-2">{isSection ? '' : item.unit || '\u2014'}</td>
                              <td className="py-2">
                                {isSection
                                  ? ''
                                  : item.qty === null || item.qty === undefined || item.qty === ''
                                    ? '\u2014'
                                    : item.qty}
                              </td>
                              <td className="py-2">{isSection ? '' : item.note || '\u2014'}</td>
                            </tr>
                          )
                        })}
                    </tbody>
                  </table>
                </div>
              )}
              {((itemsData?.total && specItems.length < itemsData.total) ||
                (!itemsData?.total && itemsData?.items?.length === specLimit)) ? (
                <div className="mt-2 flex items-center justify-between text-xs text-slate-500">
                  <span>
                    Показано {specItems.length} {itemsData?.total ? `из ${itemsData.total}` : ''}
                  </span>
                  <Button
                    tone="ghost"
                    onClick={() => setSpecOffset((o) => o + specLimit)}
                    disabled={itemsFetching}
                  >
                    Показать ещё
                  </Button>
                </div>
              ) : null}
            </div>

            <div className="rounded-2xl border border-slate-200 bg-white p-3">
              {specDraftItems.length === 0 ? (
                <div className="rounded-xl border border-dashed border-slate-200 p-4 text-sm text-slate-500">
                  Выберите позиции слева
                </div>
              ) : (
                  <div className="max-h-[420px] overflow-auto">
                    <table className="w-full text-sm">
                      <thead className="text-xs text-slate-500">
                        <tr>
                          <th className="py-2 text-left">№</th>
                          <th className="py-2 text-left">Наименование материала по спецификации</th>
                          <th className="py-2 text-left">Тип, марка</th>
                          <th className="py-2 text-left">Код</th>
                          <th className="py-2 text-left">Завод-изготовитель</th>
                          <th className="py-2 text-left">Ед. изм</th>
                          <th className="py-2 text-left">Количество</th>
                          <th className="py-2 text-left">Примечание</th>
                        </tr>
                      </thead>
                      <tbody>
                        {specDraftItems.map((row, idx) => (
                          <tr key={row.source_item_id} className="border-t">
                            <td className="py-2">{idx + 1}</td>
                            <td className="py-2">{row.name}</td>
                            <td className="py-2">{row.type_mark || '—'}</td>
                            <td className="py-2">{row.code || '—'}</td>
                            <td className="py-2">{row.manufacturer || '—'}</td>
                            <td className="py-2">{row.unit || '—'}</td>
                            <td className="py-2">
                              <Input
                                value={row.qty_request}
                                className={
                                  !row.qty_request || parseQty(row.qty_request) <= 0 ? 'border-rose-300' : ''
                                }
                                onChange={(e) =>
                                  setSpecSelected((prev) => ({
                                    ...prev,
                                    [row.source_item_id]: { ...row, qty_request: e.target.value }
                                  }))
                                }
                              />
                            </td>
                            <td className="py-2">
                              <Input
                                value={row.note_request}
                                className={!row.note_request.trim() ? 'border-rose-300' : ''}
                                onChange={(e) =>
                                  setSpecSelected((prev) => ({
                                    ...prev,
                                    [row.source_item_id]: { ...row, note_request: e.target.value }
                                  }))
                                }
                              />
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              <div className="mt-3 flex flex-wrap gap-2">
                <Button tone="ghost" onClick={() => setSpecSelected({})}>
                  Очистить
                </Button>
                <Button tone="accent" disabled={!specValid} onClick={() => setSpecDraftReady(true)}>
                  Сформировать заявку
                </Button>
                {specDraftReady && (
                  <Button
                    onClick={async () => {
                    const res: any = await sendRequest.mutateAsync({
                      type: 'spec',
                      project_id: specProjectId || null,
                      spec_ids: specId ? [specId] : [],
                      author_id: authorId,
                      assigned_by_name: assignedByName,
                      system_unz: systemUnz,
                      priority,
                      items: specDraftItems.map((r) => ({
                        source: 'spec',
                        source_item_id: r.source_item_id,
                          qty_request: parseQty(r.qty_request),
                          note_request: r.note_request
                        }))
                      })
                      if (res?.unz) setSpecSent(res)
                    }}
                    disabled={!specValid}
                  >
                    Отправить заявку
                  </Button>
                )}
              </div>
              {!specValid && specDraftItems.length > 0 && metaValid && (
                <div className="mt-2 text-xs text-rose-600">
                  Заполните количество и примечание для каждой строки.
                </div>
              )}
              {specSent && (
                <div className="mt-3 rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-700">
                  Заявка отправлена. УНЗ: <strong>{specSent.unz}</strong>
                  <div className="mt-2">
                    <Button tone="ghost" onClick={() => downloadRequest(specSent.unz)}>
                      Скачать Excel
                    </Button>
                  </div>
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {view === 'manual' && (
        <div className="mt-6 space-y-4">
          <div className="grid gap-3 md:grid-cols-2">
            <div className="space-y-1">
              <div className="text-xs font-semibold text-slate-500">Проект</div>
              <select
                className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm"
                value={projectId || ''}
                onChange={(e) => setProjectId(e.target.value || null)}
              >
                <option value="">Все проекты</option>
                {projects.map((p) => (
                  <option key={p.project_id} value={p.project_id}>
                    {p.project_name}
                  </option>
                ))}
              </select>
            </div>
          </div>
          {metaBlock}
          <div className="rounded-2xl border border-slate-200 bg-white p-3">
            <div className="mb-2 flex items-center justify-between">
              <div className="text-sm font-semibold">Черновик заявки (ручной ввод)</div>
              <Button tone="ghost" onClick={addManualRow}>
                + Добавить позицию
              </Button>
            </div>
            {manualRows.length === 0 ? (
              <div className="rounded-xl border border-dashed border-slate-200 p-4 text-sm text-slate-500">
                Добавьте строки
              </div>
            ) : (
              <div className="max-h-[420px] overflow-auto">
                <table className="w-full text-sm">
                  <thead className="text-xs text-slate-500">
                    <tr>
                      <th className="py-2 text-left">№</th>
                      <th className="py-2 text-left">Наименование материала по спецификации</th>
                      <th className="py-2 text-left">Тип, марка</th>
                      <th className="py-2 text-left">Код</th>
                      <th className="py-2 text-left">Завод-изготовитель</th>
                      <th className="py-2 text-left">Ед. изм</th>
                      <th className="py-2 text-left">Количество</th>
                      <th className="py-2 text-left">Примечание</th>
                      <th></th>
                    </tr>
                  </thead>
                  <tbody>
                    {manualRows.map((row, index) => (
                      <tr key={row.id} className="border-t">
                        <td className="py-2 text-slate-500">{index + 1}</td>
                        <td className="py-2">
                          <Input
                            value={row.name}
                            className={!row.name.trim() ? 'border-rose-300' : ''}
                            onChange={(e) =>
                              setManualRows((prev) =>
                                prev.map((r) => (r.id === row.id ? { ...r, name: e.target.value } : r))
                              )
                            }
                          />
                        </td>
                        <td className="py-2">
                          <Input
                            value={row.type_mark}
                            onChange={(e) =>
                              setManualRows((prev) =>
                                prev.map((r) => (r.id === row.id ? { ...r, type_mark: e.target.value } : r))
                              )
                            }
                          />
                        </td>
                        <td className="py-2">
                          <Input
                            value={row.code}
                            onChange={(e) =>
                              setManualRows((prev) =>
                                prev.map((r) => (r.id === row.id ? { ...r, code: e.target.value } : r))
                              )
                            }
                          />
                        </td>
                        <td className="py-2">
                          <Input
                            value={row.manufacturer}
                            onChange={(e) =>
                              setManualRows((prev) =>
                                prev.map((r) =>
                                  r.id === row.id ? { ...r, manufacturer: e.target.value } : r
                                )
                              )
                            }
                          />
                        </td>
                        <td className="py-2">
                          <Input
                            value={row.unit}
                            onChange={(e) =>
                              setManualRows((prev) =>
                                prev.map((r) => (r.id === row.id ? { ...r, unit: e.target.value } : r))
                              )
                            }
                          />
                        </td>
                        <td className="py-2">
                          <Input
                            value={row.qty_request}
                            className={!row.qty_request || parseQty(row.qty_request) <= 0 ? 'border-rose-300' : ''}
                            onChange={(e) =>
                              setManualRows((prev) =>
                                prev.map((r) => (r.id === row.id ? { ...r, qty_request: e.target.value } : r))
                              )
                            }
                          />
                        </td>
                        <td className="py-2">
                          <Input
                            value={row.note_request}
                            className={!row.note_request.trim() ? 'border-rose-300' : ''}
                            onChange={(e) =>
                              setManualRows((prev) =>
                                prev.map((r) =>
                                  r.id === row.id ? { ...r, note_request: e.target.value } : r
                                )
                              )
                            }
                          />
                        </td>
                        <td className="py-2">
                          <Button
                            tone="ghost"
                            onClick={() => setManualRows((prev) => prev.filter((r) => r.id !== row.id))}
                          >
                            Удалить
                          </Button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
              <div className="mt-3 flex flex-wrap gap-2">
                <Button tone="ghost" onClick={() => setManualRows([])}>
                  Очистить
                </Button>
                <Button tone="accent" disabled={!manualValid} onClick={() => setManualDraftReady(true)}>
                  Сформировать заявку
                </Button>
              {manualDraftReady && (
                <Button
                  onClick={async () => {
                    const res: any = await sendRequest.mutateAsync({
                      type: 'manual',
                      project_id: projectId || null,
                      spec_ids: [],
                      author_id: authorId,
                      assigned_by_name: assignedByName,
                      system_unz: systemUnz,
                      priority,
                      items: manualRows.map((r) => ({
                        source: 'manual',
                        name: r.name,
                        type_mark: r.type_mark,
                        code: r.code,
                        manufacturer: r.manufacturer,
                        article: r.article,
                        unit: r.unit,
                        qty_request: parseQty(r.qty_request),
                        note_request: r.note_request
                      }))
                    })
                    if (res?.unz) setManualSent(res)
                  }}
                  disabled={!manualValid}
                >
                  Отправить заявку
                  </Button>
                )}
              </div>
              {!manualValid && manualRows.length > 0 && (
                <div className="mt-2 text-xs text-rose-600">
                  {!projectId
                    ? 'Выберите проект.'
                    : 'Заполните обязательные поля и количество больше 0.'}
                </div>
              )}
            {manualSent && (
              <div className="mt-3 rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-700">
                Заявка отправлена. УНЗ: <strong>{manualSent.unz}</strong>
                <div className="mt-2">
                  <Button tone="ghost" onClick={() => downloadRequest(manualSent.unz)}>
                    Скачать Excel
                  </Button>
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {view === 'registry' && (
        <div className="mt-6 space-y-4">
          <div className="grid gap-3 md:grid-cols-5">
            <Input placeholder="Поиск по УНЗ" value={registrySearch} onChange={(e) => setRegistrySearch(e.target.value)} />
            <select
              className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm"
              value={registryProject}
              onChange={(e) => setRegistryProject(e.target.value)}
            >
              <option value="">Все проекты</option>
              {projects.map((p) => (
                <option key={p.project_id} value={p.project_id}>
                  {p.project_name}
                </option>
              ))}
            </select>
            <select
              className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm"
              value={registryType}
              onChange={(e) => setRegistryType(e.target.value)}
            >
              <option value="">Все типы</option>
              <option value="spec">Из спецификации</option>
              <option value="manual">Прочие данные</option>
            </select>
            <select
              className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm"
              value={registrySystem}
              onChange={(e) => setRegistrySystem(e.target.value)}
            >
              <option value="">Все системы</option>
              {systems.map((s) => (
                <option key={s.unz} value={s.unz}>
                  {formatSystemLabel(s.unz, s.name)}
                </option>
              ))}
            </select>
            <div className="flex gap-2">
              <input
                type="date"
                className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm"
                value={registryFrom}
                onChange={(e) => setRegistryFrom(e.target.value)}
              />
              <input
                type="date"
                className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm"
                value={registryTo}
                onChange={(e) => setRegistryTo(e.target.value)}
              />
            </div>
          </div>

          {registryLoading ? (
            <div className="space-y-2">
              <Skeleton className="h-24" />
              <Skeleton className="h-24" />
            </div>
          ) : registryItems.length === 0 ? (
            <div className="rounded-xl border border-dashed border-slate-200 p-4 text-sm text-slate-500">
              Нет заявок
            </div>
          ) : (
            <div className="grid gap-4 md:grid-cols-2">
              {registryItems.map((req) => {
                const systemLabel = formatSystemLabel(req.system_unz, req.system_name)
                return (
                  <div key={req.unz} className="rounded-2xl border border-slate-200 bg-white p-4 shadow-soft">
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <div className="text-lg font-semibold">{req.unz}</div>
                        <div className="text-xs text-slate-500">
                          {formatDateTime(req.sent_at || req.created_at)}
                        </div>
                        <div className="text-xs text-slate-500">
                          Тип: {req.type === 'spec' ? 'Из спецификации' : 'Прочие данные'}
                        </div>
                        {req.project_name && (
                          <div className="text-xs text-slate-500">Проект: {req.project_name}</div>
                        )}
                        {systemLabel && (
                          <div className="text-xs text-slate-500">Система: {systemLabel}</div>
                        )}
                        {req.priority && (
                          <div className="text-xs text-slate-500">Приоритет: {req.priority}</div>
                        )}
                        {req.assigned_by_name && (
                          <div className="text-xs text-slate-500">Кто поручил: {req.assigned_by_name}</div>
                        )}
                        {req.assigned_by_phone && (
                          <div className="text-xs text-slate-500">
                            Телефон поручившего: {req.assigned_by_phone}
                          </div>
                        )}
                        {req.executor_name && (
                          <div className="text-xs text-slate-500">Кто исполняет: {req.executor_name}</div>
                        )}
                        {req.executor_phone && (
                          <div className="text-xs text-slate-500">
                            Телефон исполнителя: {req.executor_phone}
                          </div>
                        )}
                        <div className="text-xs text-slate-500">Позиции: {req.items_count}</div>
                        <div className="mt-1 flex flex-wrap gap-2 text-xs">
                          <span className="rounded-full bg-amber-100 px-2 py-0.5 text-amber-800">
                            В заявке (остаток): {req.requested_qty || 0}
                          </span>
                          <span className="rounded-full bg-emerald-100 px-2 py-0.5 text-emerald-800">
                            Закуплено: {req.purchased_qty || 0}
                          </span>
                        </div>
                      </div>
                      <Badge tone="info">{req.type}</Badge>
                    </div>
                    <div className="mt-3 flex gap-2">
                      <Button tone="ghost" onClick={() => downloadRequest(req.unz)}>
                        Выгрузить
                      </Button>
                      <Button
                        tone="ghost"
                        onClick={() => {
                          if (!confirm(`Удалить заявку ${req.unz}?`)) return
                          deleteRequest.mutate(req.unz)
                        }}
                      >
                        Удалить
                      </Button>
                    </div>
                  </div>
                )
              })}
            </div>
          )}

          {registryTotal > registryPageSize && (
            <div className="flex items-center justify-between text-xs text-slate-500">
              <span>
                Страница {registryPage} из {Math.ceil(registryTotal / registryPageSize)}
              </span>
              <div className="flex gap-2">
                <Button tone="ghost" onClick={() => setRegistryPage((p) => Math.max(1, p - 1))}>
                  Назад
                </Button>
                <Button
                  tone="ghost"
                  onClick={() => setRegistryPage((p) => Math.min(p + 1, Math.ceil(registryTotal / registryPageSize)))}
                >
                  Вперед
                </Button>
              </div>
            </div>
          )}
        </div>
      )}

      {view === 'base' && (
        <div className="mt-6 space-y-4">
          <div className="grid gap-3 md:grid-cols-[1fr_1fr_2fr]">
            <div className="space-y-1">
              <div className="text-xs font-semibold text-slate-500">Проект</div>
              <select
                className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm"
                value={baseProjectId}
                onChange={(e) => {
                  setBaseProjectId(e.target.value)
                  setBaseSpecId('')
                  setBaseOffset(0)
                  setBaseItems([])
                }}
              >
                <option value="">Все проекты</option>
                {projects.map((p) => (
                  <option key={p.project_id} value={p.project_id}>
                    {p.project_name}
                  </option>
                ))}
              </select>
            </div>
            {baseRequestType !== 'manual' && (
              <div className="space-y-1">
                <div className="text-xs font-semibold text-slate-500">Спецификация</div>
                <select
                  className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm"
                  value={baseSpecId}
                  onChange={(e) => {
                    setBaseSpecId(e.target.value)
                    setBaseOffset(0)
                    setBaseItems([])
                  }}
                >
                  <option value="">Все спецификации</option>
                  {baseSpecs.map((s) => (
                    <option key={s.spec_id} value={s.spec_id}>
                      {s.spec_name}
                    </option>
                  ))}
                </select>
              </div>
            )}
            {baseRequestType === 'manual' && (
              <div className="space-y-1">
                <div className="text-xs font-semibold text-slate-500">Система</div>
                <select
                  className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm"
                  value={baseSystemUnz}
                  onChange={(e) => {
                    setBaseSystemUnz(e.target.value)
                    setBaseOffset(0)
                    setBaseItems([])
                  }}
                >
                  <option value="">Все системы</option>
                  {systems.map((s) => (
                    <option key={s.unz} value={s.unz}>
                      {formatSystemLabel(s.unz, s.name)}
                    </option>
                  ))}
                </select>
              </div>
            )}
            <div className="space-y-1">
              <div className="text-xs font-semibold text-slate-500">Поиск</div>
              <Input
                placeholder="Поиск по name/article/manufacturer/code"
                value={baseSearch}
                onChange={(e) => setBaseSearch(e.target.value)}
              />
            </div>
          </div>

          <div className="rounded-2xl border border-slate-200 bg-white p-3">
            <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
              <div className="text-sm font-semibold">База заявок</div>
              <div className="flex flex-wrap gap-2">
                <Button
                  tone="ghost"
                  onClick={() =>
                    downloadBase(
                      {
                        projectId: baseProjectId,
                        requestType: baseRequestType,
                        ...(baseRequestType === 'manual' ? {} : { systemUnz: baseSystemUnz }),
                      },
                      `BASE_${baseProject?.project_name || 'project'}.xlsx`
                    )
                  }
                  disabled={!baseProjectId}
                >
                  {baseRequestType === 'manual' ? '\u0421\u043a\u0430\u0447\u0430\u0442\u044c \u043f\u0440\u043e\u0435\u043a\u0442' : '\u0421\u043a\u0430\u0447\u0430\u0442\u044c \u043f\u0440\u043e\u0435\u043a\u0442'}
                </Button>
                <Button
                  tone="ghost"
                  onClick={() =>
                    downloadBase(
                      {
                        projectId: baseProjectId,
                        specId: baseSpecId,
                        requestType: baseRequestType,
                        systemUnz: baseSystemUnz,
                      },
                      baseRequestType === 'manual'
                        ? `BASE_${baseSystemUnz || 'system'}.xlsx`
                        : `BASE_${baseSpec?.spec_name || 'spec'}.xlsx`
                    )
                  }
                  disabled={baseRequestType === 'manual' ? !baseSystemUnz : !baseSpecId}
                >
                  {baseRequestType === 'manual' ? '\u0421\u043a\u0430\u0447\u0430\u0442\u044c \u0441\u0438\u0441\u0442\u0435\u043c\u0443' : '\u0421\u043a\u0430\u0447\u0430\u0442\u044c \u0441\u043f\u0435\u0446\u0438\u0444\u0438\u043a\u0430\u0446\u0438\u044e'}
                </Button>
              </div>
            </div>
            {baseLoading ? (
              <div className="space-y-2">
                <Skeleton className="h-10" />
                <Skeleton className="h-10" />
              </div>
            ) : baseItems.length === 0 ? (
              <div className="rounded-xl border border-dashed border-slate-200 p-4 text-sm text-slate-500">
                Нет данных
              </div>
            ) : (
              <div className="max-h-[520px] overflow-auto">
                <table className="w-full text-sm">
                  <thead className="text-xs text-slate-500">
                    <tr>
                      <th className="py-2 text-left">№</th>
                      <th className="py-2 text-left">Наименование материала по спецификации</th>
                      <th className="py-2 text-left">Тип, марка</th>
                      <th className="py-2 text-left">Код</th>
                      <th className="py-2 text-left">Завод-изготовитель</th>
                      <th className="py-2 text-left">Ед. изм</th>
                      <th className="py-2 text-left">Количество</th>
                      <th className="py-2 text-left">Примечание</th>
                      <th className="py-2 text-left">Закуплено</th>
                      <th className="py-2 text-left">В закупке</th>
                      <th className="py-2 text-left">Не закуплено</th>
                    </tr>
                  </thead>
                  <tbody>
                    {baseItems.map((row) => {
                      const isSection =
                        Boolean(row.is_section) ||
                        (!row.pos &&
                          !row.type_mark &&
                          !row.code &&
                          !row.manufacturer &&
                          !row.article &&
                          !row.unit &&
                          Number(row.spec_qty || 0) === 0)
                      return (
                        <tr key={row.key} className={`border-t ${isSection ? 'bg-amber-100 font-semibold' : ''}`}>
                          <td className="py-2">{isSection ? '' : row.pos || '—'}</td>
                          <td className="py-2">{row.name || '—'}</td>
                          <td className="py-2">{isSection ? '' : row.type_mark || '—'}</td>
                          <td className="py-2">{isSection ? '' : row.code || '—'}</td>
                          <td className="py-2">{isSection ? '' : row.manufacturer || '—'}</td>
                          <td className="py-2">{isSection ? '' : row.article || '—'}</td>
                          <td className="py-2">{isSection ? '' : row.unit || '—'}</td>
                          <td className="py-2">
                            {isSection ? null : (
                              <div className="flex items-center gap-2">
                                <span>{row.spec_qty || 0}</span>
                                {Number(row.spec_qty || 0) > 0 &&
                                  Number(row.purchased_qty || 0) + Number(row.not_purchased_qty || 0) >
                                    Number(row.spec_qty || 0) && (
                                    <span
                                      className="inline-block h-2 w-2 rounded-full bg-rose-500"
                                      title="Закупка превышает спецификацию"
                                    />
                                  )}
                              </div>
                            )}
                          </td>
                          <td className="py-2">
                            {isSection ? null : (
                              <span className="rounded-full bg-emerald-100 px-2 py-0.5 text-emerald-800">
                                {row.purchased_qty || 0}
                              </span>
                            )}
                          </td>
                          <td className="py-2">
                            {isSection ? null : (
                              <span className="rounded-full bg-blue-100 px-2 py-0.5 text-blue-800">
                                {row.requested_qty || 0}
                              </span>
                            )}
                          </td>
                          <td className="py-2">
                            {isSection ? null : (
                              <span className="rounded-full bg-amber-100 px-2 py-0.5 text-amber-800">
                                {row.not_purchased_qty ?? 0}
                              </span>
                            )}
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            )}
            {baseData?.total && baseItems.length < baseData.total ? (
              <div className="mt-2 flex items-center justify-between text-xs text-slate-500">
                <span>
                  Показано {baseItems.length} из {baseData.total}
                </span>
                <Button tone="ghost" onClick={() => setBaseOffset((o) => o + baseLimit)}>
                  Показать ещё
                </Button>
              </div>
            ) : null}
          </div>
        </div>
      )}

    </section>
  )
}
