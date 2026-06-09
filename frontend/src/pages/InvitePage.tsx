import React, { useEffect, useMemo, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'

import { apiFetch } from '../lib/api'
import { setAuthToken } from '../lib/auth'
import { Input } from '../components/Input'
import { Button } from '../components/Button'
import { useToast } from '../lib/useToast'

const ui = {
  title: '\u0420\u0435\u0433\u0438\u0441\u0442\u0440\u0430\u0446\u0438\u044f \u043f\u043e \u0438\u043d\u0432\u0430\u0439\u0442\u0443',
  loading: '\u041f\u0440\u043e\u0432\u0435\u0440\u043a\u0430 \u0438\u043d\u0432\u0430\u0439\u0442\u0430...',
  invalid: '\u0418\u043d\u0432\u0430\u0439\u0442 \u043d\u0435\u0434\u0435\u0439\u0441\u0442\u0432\u0438\u0442\u0435\u043b\u0435\u043d',
  roleLabel: '\u041d\u0430\u0437\u043d\u0430\u0447\u0435\u043d\u043d\u0430\u044f \u0440\u043e\u043b\u044c',
  roleUser: '\u041f\u043e\u043b\u044c\u0437\u043e\u0432\u0430\u0442\u0435\u043b\u044c',
  expires: '\u0421\u0440\u043e\u043a \u0434\u0435\u0439\u0441\u0442\u0432\u0438\u044f',
  username: '\u041b\u043e\u0433\u0438\u043d',
  fullName: '\u0424\u0418\u041e',
  password: '\u041f\u0430\u0440\u043e\u043b\u044c',
  confirm: '\u041f\u043e\u0432\u0442\u043e\u0440 \u043f\u0430\u0440\u043e\u043b\u044f',
  submit: '\u0417\u0430\u0440\u0435\u0433\u0438\u0441\u0442\u0440\u0438\u0440\u043e\u0432\u0430\u0442\u044c\u0441\u044f',
  missing: '\u0417\u0430\u043f\u043e\u043b\u043d\u0438\u0442\u0435 \u043e\u0431\u044f\u0437\u0430\u0442\u0435\u043b\u044c\u043d\u044b\u0435 \u043f\u043e\u043b\u044f',
  mismatch: '\u041f\u0430\u0440\u043e\u043b\u0438 \u043d\u0435 \u0441\u043e\u0432\u043f\u0430\u0434\u0430\u044e\u0442',
}

export const InvitePage: React.FC = () => {
  const { token } = useParams()
  const navigate = useNavigate()
  const { push } = useToast()

  const [loading, setLoading] = useState(true)
  const [invite, setInvite] = useState<any>(null)
  const [username, setUsername] = useState('')
  const [fullName, setFullName] = useState('')
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')

  const roleLabels = useMemo(() => ({ user: ui.roleUser }), [])

  useEffect(() => {
    const load = async () => {
      if (!token) return
      try {
        const data = await apiFetch(`/auth/invite/${token}`)
        setInvite(data)
        if (data.full_name) setFullName(data.full_name)
      } catch (err: any) {
        push(err.message || ui.invalid, 'error')
      } finally {
        setLoading(false)
      }
    }
    load()
  }, [token, push])

  const handleComplete = async () => {
    if (!token) return
    if (!username.trim() || !password || !confirm) {
      push(ui.missing, 'error')
      return
    }
    if (password !== confirm) {
      push(ui.mismatch, 'error')
      return
    }
    try {
      const data = await apiFetch('/auth/complete-invite', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          token,
          username: username.trim(),
          password,
          full_name: fullName?.trim() || undefined,
        }),
      })
      setAuthToken(data.token)
      navigate('/projects')
    } catch (err: any) {
      push(err.message || ui.invalid, 'error')
    }
  }

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center px-4">
        <div className="glass grid-card w-full max-w-md p-6 text-sm text-slate-500">{ui.loading}</div>
      </div>
    )
  }

  if (!invite || invite.ok === false) {
    return (
      <div className="flex min-h-screen items-center justify-center px-4">
        <div className="glass grid-card w-full max-w-md p-6 text-sm text-slate-500">
          {invite?.message || ui.invalid}
        </div>
      </div>
    )
  }

  const roleLabel = roleLabels[invite.role] || ui.roleUser
  const expiresAt = invite.expires_at ? new Date(invite.expires_at).toLocaleString() : ''

  return (
    <div className="flex min-h-screen items-center justify-center px-4">
      <div className="glass grid-card w-full max-w-md space-y-4 p-6">
        <h1 className="text-xl font-semibold">{ui.title}</h1>
        <div className="rounded-2xl border border-slate-200 bg-white p-4 text-sm">
          <div className="text-xs text-slate-500">{ui.roleLabel}</div>
          <div className="font-semibold">{roleLabel}</div>
          {expiresAt ? (
            <div className="mt-2 text-xs text-slate-500">
              {ui.expires}: {expiresAt}
            </div>
          ) : null}
        </div>
        <Input
          placeholder={ui.username}
          value={username}
          onChange={(e) => setUsername(e.target.value)}
        />
        <Input
          placeholder={ui.fullName}
          value={fullName}
          onChange={(e) => setFullName(e.target.value)}
        />
        <Input
          type="password"
          placeholder={ui.password}
          value={password}
          onChange={(e) => setPassword(e.target.value)}
        />
        <Input
          type="password"
          placeholder={ui.confirm}
          value={confirm}
          onChange={(e) => setConfirm(e.target.value)}
        />
        <Button onClick={handleComplete} className="w-full">
          {ui.submit}
        </Button>
      </div>
    </div>
  )
}
