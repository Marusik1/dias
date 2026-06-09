import React, { useEffect, useMemo, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'

import { apiFetch, getAdminPassword } from '../lib/api'
import { Input } from '../components/Input'
import { Button } from '../components/Button'
import { useToast } from '../lib/useToast'

const ui = {
  title: '\u0418\u043d\u0432\u0430\u0439\u0442\u044b',
  subtitle: '\u0421\u043e\u0437\u0434\u0430\u043d\u0438\u0435 \u0438\u043d\u0432\u0430\u0439\u0442-\u0441\u0441\u044b\u043b\u043e\u043a',
  adminPassword: '\u041f\u0430\u0440\u043e\u043b\u044c \u0430\u0434\u043c\u0438\u043d\u0438\u0441\u0442\u0440\u0430\u0442\u043e\u0440\u0430',
  save: '\u0421\u043e\u0445\u0440\u0430\u043d\u0438\u0442\u044c',
  fullName: '\u0424\u0418\u041e (\u043e\u043f\u0446\u0438\u043e\u043d\u0430\u043b\u044c\u043d\u043e)',
  email: 'Email (\u043e\u043f\u0446\u0438\u043e\u043d\u0430\u043b\u044c\u043d\u043e)',
  ttl: '\u0421\u0440\u043e\u043a (\u0434\u043d\u0435\u0439)',
  create: '\u0421\u043e\u0437\u0434\u0430\u0442\u044c \u0441\u0441\u044b\u043b\u043a\u0443',
  multiUse: '\u041c\u043d\u043e\u0433\u043e\u0440\u0430\u0437\u043e\u0432\u0430\u044f \u0441\u0441\u044b\u043b\u043a\u0430',
  inviteUrl: '\u0421\u0441\u044b\u043b\u043a\u0430',
  copy: '\u041a\u043e\u043f\u0438\u0440\u043e\u0432\u0430\u0442\u044c',
  saved: '\u041f\u0430\u0440\u043e\u043b\u044c \u0441\u043e\u0445\u0440\u0430\u043d\u0451\u043d',
  created: '\u0418\u043d\u0432\u0430\u0439\u0442 \u0441\u043e\u0437\u0434\u0430\u043d',
  copied: '\u0421\u0441\u044b\u043b\u043a\u0430 \u0441\u043a\u043e\u043f\u0438\u0440\u043e\u0432\u0430\u043d\u0430',
  rolesTitle: '\u0420\u043e\u043b\u0438 \u043f\u043e\u043b\u044c\u0437\u043e\u0432\u0430\u0442\u0435\u043b\u0435\u0439',
  role: '\u0420\u043e\u043b\u044c',
  roleSaved: '\u0420\u043e\u043b\u044c \u043e\u0431\u043d\u043e\u0432\u043b\u0435\u043d\u0430',
  deleteUser: '\u0423\u0434\u0430\u043b\u0438\u0442\u044c',
  deleteConfirm: '\u0423\u0434\u0430\u043b\u0438\u0442\u044c \u043f\u043e\u043b\u044c\u0437\u043e\u0432\u0430\u0442\u0435\u043b\u044f?',
  deleteSuccess: '\u041f\u043e\u043b\u044c\u0437\u043e\u0432\u0430\u0442\u0435\u043b\u044c \u0443\u0434\u0430\u043b\u0451\u043d',
  migrateTitle: '\u041c\u0438\u0433\u0440\u0430\u0446\u0438\u044f Excel \u2192 Postgres',
  migrateHint: '\u0417\u0430\u0433\u0440\u0443\u0437\u0438\u0442\u0435 db.xlsx \u0441\u043e \u0441\u0442\u0430\u0440\u044b\u043c\u0438 \u0434\u0430\u043d\u043d\u044b\u043c\u0438',
  migratePick: '\u0412\u044b\u0431\u0435\u0440\u0438\u0442\u0435 \u0444\u0430\u0439\u043b',
  migrateRun: '\u041f\u0435\u0440\u0435\u043d\u0435\u0441\u0442\u0438 \u0432 Postgres',
  migrateDone: '\u041c\u0438\u0433\u0440\u0430\u0446\u0438\u044f \u0437\u0430\u0432\u0435\u0440\u0448\u0435\u043d\u0430',
}

const ROLE_OPTIONS = ['\u0421\u043f\u0435\u0446\u0438\u0430\u043b\u0438\u0441\u0442', '\u0420\u0443\u043a\u043e\u0432\u043e\u0434\u0438\u0442\u0435\u043b\u044c']

export const AdminInvitesPage: React.FC = () => {
  const { push } = useToast()
  const queryClient = useQueryClient()
  const [fullName, setFullName] = useState('')
  const [email, setEmail] = useState('')
  const [ttlDays, setTtlDays] = useState('3650')
  const [multiUse, setMultiUse] = useState(true)
  const [adminPassword, setAdminPassword] = useState(getAdminPassword())
  const [inviteUrl, setInviteUrl] = useState('')
  const [loading, setLoading] = useState(false)
  const [migrateLoading, setMigrateLoading] = useState(false)
  const [migrateFile, setMigrateFile] = useState<File | null>(null)
  const [roleDrafts, setRoleDrafts] = useState<Record<string, string>>({})

  const { data: usersData, isLoading: usersLoading } = useQuery({
    queryKey: ['admin-users-roles'],
    queryFn: () => apiFetch('/reference/users'),
  })

  const users = (usersData || []) as any[]

  useEffect(() => {
    if (!users.length) return
    const next: Record<string, string> = {}
    users.forEach((u) => {
      const id = String(u.id || u.user_id || u.username || u.full_name)
      const role = String(u.role || '').trim()
      next[id] = role || ROLE_OPTIONS[0]
    })
    setRoleDrafts(next)
  }, [users])

  const roleRows = useMemo(
    () =>
      (() => {
        const seen = new Set<string>()
        const rows: Array<{ id: string; full_name: string; username: string; role: string }> = []
        users.forEach((u) => {
          const fullName = String(u.full_name || '').trim()
          if (!fullName) return
          const key = fullName.toLowerCase()
          if (seen.has(key)) return
          seen.add(key)
          rows.push({
            id: String(u.id || u.user_id || u.username || u.full_name),
            full_name: fullName,
            username: String(u.username || '').trim(),
            role: String(u.role || '').trim(),
          })
        })
        return rows
      })(),
    [users]
  )

  const handleSaveAdminPassword = () => {
    if (!adminPassword) return
    sessionStorage.setItem('admin_password', adminPassword)
    localStorage.removeItem('admin_password')
    push(ui.saved, 'success')
  }

  const handleCreateInvite = async () => {
    setLoading(true)
    try {
      const payload: any = {}
      if (fullName.trim()) payload.full_name = fullName.trim()
      if (email.trim()) payload.email = email.trim()
      if (ttlDays.trim()) payload.ttl_days = Number(ttlDays)
      payload.multi_use = multiUse
      const data = await apiFetch(
        '/admin/invites',
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        },
        true
      )
      setInviteUrl(data.invite_url || '')
      push(ui.created, 'success')
    } catch (err: any) {
      push(err.message || '\u041e\u0448\u0438\u0431\u043a\u0430', 'error')
    } finally {
      setLoading(false)
    }
  }

  const handleCopy = async () => {
    if (!inviteUrl) return
    try {
      await navigator.clipboard.writeText(inviteUrl)
      push(ui.copied, 'success')
    } catch {
      // ignore
    }
  }

  const handleMigrate = async () => {
    if (!migrateFile) {
      push(ui.migratePick, 'error')
      return
    }
    setMigrateLoading(true)
    try {
      const form = new FormData()
      form.append('file', migrateFile)
      const res = await apiFetch('/admin/migrate/excel-to-pg/upload', { method: 'POST', body: form }, true)
      push(`${ui.migrateDone}: ${Object.keys(res?.counts || {}).length} таблиц`, 'success')
    } catch (err: any) {
      push(err.message || '\u041e\u0448\u0438\u0431\u043a\u0430', 'error')
    } finally {
      setMigrateLoading(false)
    }
  }

  return (
    <section className="glass grid-card p-6">
      <div className="mb-4">
        <h2 className="text-lg font-semibold">{ui.title}</h2>
        <p className="text-sm text-slate-500">{ui.subtitle}</p>
      </div>

      <div className="mb-4 grid gap-2">
        <div className="text-xs uppercase tracking-widest text-slate-500">{ui.adminPassword}</div>
        <div className="flex flex-wrap gap-2">
          <Input
            type="password"
            value={adminPassword}
            onChange={(e) => setAdminPassword(e.target.value)}
          />
          <Button onClick={handleSaveAdminPassword} tone="ghost">{ui.save}</Button>
        </div>
      </div>

      <div className="mb-4 grid gap-2 rounded-2xl border border-slate-200 bg-white p-4 text-sm">
        <div className="text-xs uppercase tracking-widest text-slate-500">{ui.migrateTitle}</div>
        <div className="text-xs text-slate-500">{ui.migrateHint}</div>
        <input
          type="file"
          accept=".xlsx"
          onChange={(e) => setMigrateFile(e.target.files?.[0] || null)}
        />
        <Button onClick={handleMigrate} disabled={migrateLoading} tone="accent">
          {migrateLoading ? '...' : ui.migrateRun}
        </Button>
      </div>

      <div className="grid gap-3 rounded-2xl border border-slate-200 bg-white p-4 text-sm">
        <Input
          placeholder={ui.fullName}
          value={fullName}
          onChange={(e) => setFullName(e.target.value)}
        />
        <Input
          placeholder={ui.email}
          value={email}
          onChange={(e) => setEmail(e.target.value)}
        />
        <Input
          placeholder={ui.ttl}
          value={ttlDays}
          onChange={(e) => setTtlDays(e.target.value)}
        />
        <label className="flex items-center gap-2 text-sm text-slate-600">
          <input
            type="checkbox"
            checked={multiUse}
            onChange={(e) => setMultiUse(e.target.checked)}
          />
          {ui.multiUse}
        </label>
        <Button onClick={handleCreateInvite} disabled={loading} tone="accent">
          {loading ? '...' : ui.create}
        </Button>
      </div>

      {inviteUrl ? (
        <div className="mt-4 grid gap-2 rounded-2xl border border-slate-200 bg-white p-4 text-sm">
          <div className="text-xs uppercase tracking-widest text-slate-500">{ui.inviteUrl}</div>
          <div className="flex flex-wrap items-center gap-2">
            <Input value={inviteUrl} readOnly />
            <Button onClick={handleCopy} tone="ghost">{ui.copy}</Button>
          </div>
        </div>
      ) : null}

      <div className="mt-6 rounded-2xl border border-slate-200 bg-white p-4 text-sm">
        <div className="mb-3 text-xs uppercase tracking-widest text-slate-500">{ui.rolesTitle}</div>
        {usersLoading ? (
          <div className="text-xs text-slate-500">...</div>
        ) : (
          <div className="grid gap-3">
            {roleRows.map((row) => (
              <div key={row.id} className="flex flex-wrap items-center gap-2">
                <div className="min-w-[220px] font-medium">{row.full_name}</div>
                <div className="min-w-[140px] text-xs text-slate-500">{row.username || '-'}</div>
                <select
                  className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm"
                  value={roleDrafts[row.id] || ROLE_OPTIONS[0]}
                  onChange={(e) =>
                    setRoleDrafts((prev) => ({ ...prev, [row.id]: e.target.value }))
                  }
                >
                  {ROLE_OPTIONS.map((opt) => (
                    <option key={opt} value={opt}>
                      {opt}
                    </option>
                  ))}
                </select>
                <Button
                  tone="ghost"
                  onClick={async () => {
                    try {
                      await apiFetch(
                        '/admin/users',
                        {
                          method: 'POST',
                          headers: { 'Content-Type': 'application/json' },
                          body: JSON.stringify({
                            full_name: row.full_name,
                            username: row.username || row.full_name,
                            role: roleDrafts[row.id] || ROLE_OPTIONS[0],
                            password: null,
                          }),
                        },
                        true
                      )
                      push(ui.roleSaved, 'success')
                      queryClient.invalidateQueries({ queryKey: ['admin-users-roles'] })
                    } catch (err: any) {
                      push(err.message || '\u041e\u0448\u0438\u0431\u043a\u0430', 'error')
                    }
                  }}
                >
                  {ui.save}
                </Button>
                <Button
                  tone="ghost"
                  onClick={async () => {
                    if (!window.confirm(ui.deleteConfirm)) return
                    try {
                      await apiFetch(
                        '/admin/users/delete',
                        {
                          method: 'POST',
                          headers: { 'Content-Type': 'application/json' },
                          body: JSON.stringify({ full_name: row.full_name }),
                        },
                        true
                      )
                      push(ui.deleteSuccess, 'success')
                      queryClient.invalidateQueries({ queryKey: ['admin-users-roles'] })
                    } catch (err: any) {
                      push(err.message || '\u041e\u0448\u0438\u0431\u043a\u0430', 'error')
                    }
                  }}
                >
                  {ui.deleteUser}
                </Button>
              </div>
            ))}
            {roleRows.length === 0 ? (
              <div className="text-xs text-slate-500">\u041d\u0435\u0442 \u043f\u043e\u043b\u044c\u0437\u043e\u0432\u0430\u0442\u0435\u043b\u0435\u0439</div>
            ) : null}
          </div>
        )}
      </div>
    </section>
  )
}
