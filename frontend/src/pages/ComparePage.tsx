import React, { useEffect, useMemo, useState } from 'react'
import { ColumnDef } from '@tanstack/react-table'
import { useQuery } from '@tanstack/react-query'

import { apiFetch } from '../lib/api'
import { useProject } from '../lib/useProject'
import { DataTable } from '../components/DataTable'
import { Tabs } from '../components/Tabs'
import { Input } from '../components/Input'
import { Badge } from '../components/Badge'
import { Button } from '../components/Button'
import { Skeleton } from '../components/Skeleton'

const fieldLabels: Record<string, string> = {
  pos: 'Позиция',
  name: 'Наименование',
  qty: 'Кол-во',
  unit: 'Ед.',
  type_mark: 'Тип/марка',
  vendor: 'Завод',
  manufacturer: 'Производитель',
  article: 'Артикул',
  mass: 'Масса',
  note: 'Примечание',
  section: 'Раздел'
}

const diffFieldOrder = [
  'pos',
  'name',
  'type_mark',
  'manufacturer',
  'article',
  'vendor',
  'unit',
  'qty',
  'mass',
  'note'
]

const normStr = (value: any) => (value ?? '').toString().trim().toLowerCase()

const normalizeUnitMass = (row: any) => {
  const unit = row?.unit ?? ''
  const mass = row?.mass ?? ''
  const unitText = String(unit).trim()
  const massText = String(mass).trim()
  const numericUnit = unitText !== '' && /^[+-]?\d+(?:[.,]\d+)?$/.test(unitText)
  if (numericUnit && (!massText || massText === unitText)) {
    return { unit: '', mass: unitText }
  }
  return { unit: unitText, mass: massText }
}

const displayValue = (row: any, field: string) => {
  if (!row) return '—'
  if (field === 'unit' || field === 'mass') {
    const fixed = normalizeUnitMass(row)
    return field === 'unit' ? fixed.unit || '—' : fixed.mass || '—'
  }
  const value = row[field]
  return value === null || value === undefined || value === '' ? '—' : value
}

const matchKey = (item: any) => {
  const article = normStr(item.article)
  const unit = normStr(item.unit)
  const code = normStr(item.code)
  const normalizedKey = normStr(item.normalized_key)
  if (article) return `article|${article}|${unit}`
  if (code) return `code|${code}|${unit}`
  return `norm|${normalizedKey}`
}

const toNumber = (value: any) => {
  if (value === null || value === undefined || value === '') return null
  const num = Number(value)
  return Number.isFinite(num) ? num : null
}

const aggregateItems = (items: any[]) => {
  const map = new Map<string, any>()
  items.forEach((item) => {
    const key = matchKey(item)
    if (!map.has(key)) {
      map.set(key, { ...item, _key: key })
      return
    }
    const existing = map.get(key)
    const existingQty = toNumber(existing.qty)
    const newQty = toNumber(item.qty)
    if (existingQty !== null && newQty !== null) {
      existing.qty = existingQty + newQty
    }
  })
  const list = Array.from(map.values())
  list.sort((a, b) =>
    String(a.name || '').localeCompare(String(b.name || ''), 'ru', { numeric: true })
  )
  return list
}

export const ComparePage: React.FC = () => {
  const { projectId } = useProject()
  const [mode, setMode] = useState<'specs' | 'projects'>('specs')
  const [projectForSpecs, setProjectForSpecs] = useState(projectId || '')
  const [specA, setSpecA] = useState('')
  const [specB, setSpecB] = useState('')
  const [projectA, setProjectA] = useState('')
  const [projectB, setProjectB] = useState('')
  const [tab, setTab] = useState<'added' | 'removed' | 'changed'>('added')
  const [onlyQty, setOnlyQty] = useState(false)
  const [onlyMfgArticle, setOnlyMfgArticle] = useState(false)
  const [q, setQ] = useState('')
  const [colorView, setColorView] = useState(false)

  useEffect(() => {
    if (projectId) setProjectForSpecs(projectId)
  }, [projectId])

  const { data: projectsData } = useQuery({ queryKey: ['projects'], queryFn: () => apiFetch('/projects') })
  const projects = (projectsData || []) as any[]

  const { data: specsData } = useQuery({
    queryKey: ['specs', projectForSpecs],
    queryFn: () => apiFetch(`/projects/${projectForSpecs}/specs`),
    enabled: Boolean(projectForSpecs)
  })
  const specs = (specsData || []) as any[]

  const compareParams = new URLSearchParams()
  if (q) compareParams.set('q', q)
  if (onlyQty) compareParams.set('only_qty', 'true')
  if (onlyMfgArticle) compareParams.set('only_mfg_article', 'true')

  const { data: diffData } = useQuery({
    queryKey: ['compare', mode, projectForSpecs, specA, specB, projectA, projectB, onlyQty, onlyMfgArticle, q],
    queryFn: () => {
      if (mode === 'specs') {
        compareParams.set('project_id', projectForSpecs)
        compareParams.set('spec_a', specA)
        compareParams.set('spec_b', specB)
        return apiFetch(`/compare/specs?${compareParams.toString()}`)
      }
      compareParams.set('project_a', projectA)
      compareParams.set('project_b', projectB)
      return apiFetch(`/compare/projects?${compareParams.toString()}`)
    },
    enabled:
      (mode === 'specs' && Boolean(projectForSpecs) && Boolean(specA) && Boolean(specB)) ||
      (mode === 'projects' && Boolean(projectA) && Boolean(projectB))
  })

  const added = (diffData?.added || []) as any[]
  const removed = (diffData?.removed || []) as any[]
  const changed = (diffData?.changed || []) as any[]

  const canColorView =
    mode === 'specs'
      ? Boolean(projectForSpecs) && Boolean(specA) && Boolean(specB)
      : Boolean(projectA) && Boolean(projectB)

  const { data: itemsAData, isLoading: isLoadingA } = useQuery({
    queryKey: ['compare-items-a', projectForSpecs, specA, colorView],
    queryFn: () =>
      apiFetch(`/items?project_id=${projectForSpecs}&spec_id=${specA}&limit=5000&offset=0`),
    enabled: Boolean(colorView && mode === 'specs' && projectForSpecs && specA)
  })

  const { data: itemsBData, isLoading: isLoadingB } = useQuery({
    queryKey: ['compare-items-b', projectForSpecs, specB, colorView],
    queryFn: () =>
      apiFetch(`/items?project_id=${projectForSpecs}&spec_id=${specB}&limit=5000&offset=0`),
    enabled: Boolean(colorView && mode === 'specs' && projectForSpecs && specB)
  })

  const itemsA = useMemo(() => aggregateItems(itemsAData?.items || []), [itemsAData])
  const itemsB = useMemo(() => aggregateItems(itemsBData?.items || []), [itemsBData])

  const removedKeys = useMemo(() => new Set(removed.map(matchKey)), [removed])
  const addedKeys = useMemo(() => new Set(added.map(matchKey)), [added])
  const changedKeys = useMemo(() => new Set(changed.map((row: any) => row.key)), [changed])

  const columnsBase: ColumnDef<any>[] = useMemo(
    () => [
      { header: 'Наименование', accessorKey: 'name' },
      { header: 'Кол-во', accessorKey: 'qty' },
      { header: 'Ед.', accessorKey: 'unit' },
      { header: 'Производитель', accessorKey: 'manufacturer' },
      { header: 'Артикул', accessorKey: 'article' },
      { header: 'Завод', accessorKey: 'vendor' }
    ],
    []
  )

  const columnsChanged: ColumnDef<any>[] = useMemo(
    () => [
      {
        header: 'Позиция',
        cell: ({ row }) => (
          <Badge tone="info">{row.original.after?.pos || row.original.before?.pos || '—'}</Badge>
        )
      },
      {
        header: 'Изменения',
        cell: ({ row }) => (
          <div className="space-y-2 text-xs">
            {Object.entries(row.original.changes || {})
              .filter(([field]) => field !== 'code')
              .map(([field, value]: any) => (
              <div key={field} className="rounded-lg border border-emerald-200 bg-emerald-50 px-2 py-2">
                <div className="text-[10px] uppercase tracking-wide text-emerald-700">
                  {fieldLabels[field] || field}
                </div>
                <div className="mt-1 flex flex-wrap items-center gap-2">
                  <span className="rounded-md bg-white px-2 py-1 text-slate-600 underline decoration-emerald-300">
                    {field === 'unit' || field === 'mass'
                      ? displayValue(row.original.before, field)
                      : value.before ?? '—'}
                  </span>
                  <span className="text-slate-400">→</span>
                  <span className="rounded-md bg-emerald-100 px-2 py-1 text-emerald-700 underline decoration-emerald-500">
                    {field === 'unit' || field === 'mass'
                      ? displayValue(row.original.after, field)
                      : value.after ?? '—'}
                  </span>
                </div>
              </div>
            ))}
          </div>
        )
      },
      {
        header: 'Наименование',
        cell: ({ row }) => <div className="text-sm font-semibold">{row.original.after?.name}</div>
      }
    ],
    []
  )

  const renderColorChanged = () => (
    <div className="space-y-4">
      {changed.map((row) => {
        const changes = row.changes || {}
        return (
          <div key={row.key} className="rounded-2xl border border-slate-200 bg-white p-4">
            <div className="mb-3 flex flex-wrap items-center gap-2">
              <Badge tone="info">{row.after?.pos || row.before?.pos || '—'}</Badge>
              <span className="text-xs text-slate-400">Было (A) слева, стало (B) справа</span>
            </div>
            <div className="grid gap-4 md:grid-cols-2">
              <div className="rounded-xl border border-rose-200 bg-rose-50/60 p-3">
                <div className="mb-2 text-xs font-semibold text-rose-700">Было (A)</div>
                <div className="space-y-2">
                  {diffFieldOrder.map((field) => {
                    const isChanged = Boolean(changes[field])
                    return (
                      <div key={field} className="flex items-start justify-between gap-3 text-xs">
                        <span className="text-slate-500">{fieldLabels[field] || field}</span>
                        <span
                          className={`rounded-md px-2 py-1 ${
                            isChanged
                              ? 'border border-rose-200 bg-rose-100 text-rose-700'
                              : 'border border-slate-200 bg-white text-slate-600'
                          }`}
                        >
                          {displayValue(row.before, field)}
                        </span>
                      </div>
                    )
                  })}
                </div>
              </div>
              <div className="rounded-xl border border-emerald-200 bg-emerald-50/60 p-3">
                <div className="mb-2 text-xs font-semibold text-emerald-700">Стало (B)</div>
                <div className="space-y-2">
                  {diffFieldOrder.map((field) => {
                    const isChanged = Boolean(changes[field])
                    return (
                      <div key={field} className="flex items-start justify-between gap-3 text-xs">
                        <span className="text-slate-500">{fieldLabels[field] || field}</span>
                        <span
                          className={`rounded-md px-2 py-1 ${
                            isChanged
                              ? 'border border-emerald-200 bg-emerald-100 text-emerald-700'
                              : 'border border-slate-200 bg-white text-slate-600'
                          }`}
                        >
                          {displayValue(row.after, field)}
                        </span>
                      </div>
                    )
                  })}
                </div>
              </div>
            </div>
          </div>
        )
      })}
    </div>
  )

  const renderSideBySideLists = () => {
    if (mode !== 'specs' || !colorView || !canColorView) return null
    return (
      <div className="mt-6 grid gap-4 lg:grid-cols-2">
        <div className="glass grid-card p-4">
          <div className="mb-3 flex items-center justify-between">
            <div>
              <div className="text-sm font-semibold">Базовая спецификация (A)</div>
              <div className="text-xs text-slate-500">Красным — отсутствует в B</div>
            </div>
            <Badge tone="info">{itemsA.length}</Badge>
          </div>
          {isLoadingA ? (
            <Skeleton className="h-12" />
          ) : (
            <DataTable
              data={itemsA}
              columns={columnsBase}
              rowClassName={(row) =>
                changedKeys.has(row._key)
                  ? 'bg-amber-50/60'
                  : removedKeys.has(row._key)
                    ? 'bg-rose-50/70'
                    : ''
              }
            />
          )}
        </div>
        <div className="glass grid-card p-4">
          <div className="mb-3 flex items-center justify-between">
            <div>
              <div className="text-sm font-semibold">Дополнение (B)</div>
              <div className="text-xs text-slate-500">Зелёным — добавлено в B</div>
            </div>
            <Badge tone="info">{itemsB.length}</Badge>
          </div>
          {isLoadingB ? (
            <Skeleton className="h-12" />
          ) : (
            <DataTable
              data={itemsB}
              columns={columnsBase}
              rowClassName={(row) =>
                changedKeys.has(row._key)
                  ? 'bg-amber-50/60'
                  : addedKeys.has(row._key)
                    ? 'bg-emerald-50/70'
                    : ''
              }
            />
          )}
        </div>
      </div>
    )
  }

  const renderContent = () => {
    if (tab === 'changed') {
      return colorView ? renderColorChanged() : (
        <DataTable data={changed} columns={columnsChanged} rowClassName={() => 'bg-emerald-50/40'} />
      )
    }
    if (tab === 'added') {
      return (
        <DataTable data={added} columns={columnsBase} rowClassName={() => 'bg-emerald-50/60'} />
      )
    }
    return (
      <DataTable data={removed} columns={columnsBase} />
    )
  }

  return (
    <section className="glass grid-card p-6">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-lg font-semibold">Сравнение</h2>
          <p className="text-sm text-slate-500">Сравнение спецификаций и проектов (для дополняемых версий)</p>
        </div>
        <Tabs
          tabs={[
            { id: 'specs', label: 'Сравнение спецификаций' },
            { id: 'projects', label: 'Сравнение проектов' }
          ]}
          active={mode}
          onChange={(id) => setMode(id as 'specs' | 'projects')}
        />
      </div>

      <div className="mb-4 grid gap-2 sm:flex sm:flex-wrap sm:items-center">
        {mode === 'specs' ? (
          <>
            <select
              className="w-full rounded-full border border-slate-200 bg-white px-4 py-2 text-xs font-semibold sm:w-auto"
              value={projectForSpecs}
              onChange={(e) => setProjectForSpecs(e.target.value)}
            >
              <option value="">Проект</option>
              {projects.map((p) => (
                <option key={p.project_id} value={p.project_id}>
                  {p.project_name}
                </option>
              ))}
            </select>
            <select
              className="w-full rounded-full border border-slate-200 bg-white px-4 py-2 text-xs font-semibold sm:w-auto"
              value={specA}
              onChange={(e) => setSpecA(e.target.value)}
            >
              <option value="">Базовая спецификация (A)</option>
              {specs.map((s) => (
                <option key={s.spec_id} value={s.spec_id}>
                  {s.spec_name}
                </option>
              ))}
            </select>
            <select
              className="w-full rounded-full border border-slate-200 bg-white px-4 py-2 text-xs font-semibold sm:w-auto"
              value={specB}
              onChange={(e) => setSpecB(e.target.value)}
            >
              <option value="">Дополнение (B)</option>
              {specs.map((s) => (
                <option key={s.spec_id} value={s.spec_id}>
                  {s.spec_name}
                </option>
              ))}
            </select>
          </>
        ) : (
          <>
            <select
              className="w-full rounded-full border border-slate-200 bg-white px-4 py-2 text-xs font-semibold sm:w-auto"
              value={projectA}
              onChange={(e) => setProjectA(e.target.value)}
            >
              <option value="">Проект A</option>
              {projects.map((p) => (
                <option key={p.project_id} value={p.project_id}>
                  {p.project_name}
                </option>
              ))}
            </select>
            <select
              className="w-full rounded-full border border-slate-200 bg-white px-4 py-2 text-xs font-semibold sm:w-auto"
              value={projectB}
              onChange={(e) => setProjectB(e.target.value)}
            >
              <option value="">Проект B</option>
              {projects.map((p) => (
                <option key={p.project_id} value={p.project_id}>
                  {p.project_name}
                </option>
              ))}
            </select>
          </>
        )}
        <Input
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Поиск"
          className="w-full sm:max-w-[200px]"
        />
        <label className="flex w-full items-center gap-2 text-xs sm:w-auto">
          <input type="checkbox" checked={onlyQty} onChange={(e) => setOnlyQty(e.target.checked)} />
          Только количество
        </label>
        <label className="flex w-full items-center gap-2 text-xs sm:w-auto">
          <input
            type="checkbox"
            checked={onlyMfgArticle}
            onChange={(e) => setOnlyMfgArticle(e.target.checked)}
          />
          Только производитель/артикул
        </label>
        <Button tone={colorView ? 'accent' : 'ghost'} onClick={() => setColorView((v) => !v)} disabled={!canColorView}>
          Сравнение в цвете
        </Button>
      </div>

      <Tabs
        tabs={[
          { id: 'added', label: `Добавлено (${added.length})` },
          { id: 'removed', label: `Удалено (${removed.length})` },
          { id: 'changed', label: `Изменено (${changed.length})` }
        ]}
        active={tab}
        onChange={(id) => setTab(id as 'added' | 'removed' | 'changed')}
      />

      <div className="mt-4">{renderContent()}</div>
      {renderSideBySideLists()}
    </section>
  )
}
