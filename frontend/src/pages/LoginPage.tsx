import React, { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'

import { apiFetch } from '../lib/api'
import { setAuthToken, getAuthToken } from '../lib/auth'
import { Input } from '../components/Input'
import { Button } from '../components/Button'
import { useToast } from '../lib/useToast'

const ui = {
  title: '\u0412\u0445\u043e\u0434',
  username: '\u041b\u043e\u0433\u0438\u043d',
  password: '\u041f\u0430\u0440\u043e\u043b\u044c',
  submit: '\u0412\u043e\u0439\u0442\u0438',
  error: '\u041d\u0435 \u0443\u0434\u0430\u043b\u043e\u0441\u044c \u0432\u043e\u0439\u0442\u0438',
}

export const LoginPage: React.FC = () => {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [loading, setLoading] = useState(false)
  const navigate = useNavigate()
  const { push } = useToast()

  useEffect(() => {
    if (getAuthToken()) navigate('/projects')
  }, [navigate])

  const handleLogin = async () => {
    if (!username.trim() || !password) return
    setLoading(true)
    try {
      const data = await apiFetch('/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username: username.trim(), password }),
      })
      setAuthToken(data.token)
      navigate('/projects')
    } catch (err: any) {
      push(err.message || ui.error, 'error')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center px-4">
      <form
        className="glass grid-card w-full max-w-md space-y-4 p-6"
        onSubmit={(e) => {
          e.preventDefault()
          handleLogin()
        }}
      >
        <h1 className="text-xl font-semibold">{ui.title}</h1>
        <Input
          placeholder={ui.username}
          value={username}
          onChange={(e) => setUsername(e.target.value)}
        />
        <Input
          type="password"
          placeholder={ui.password}
          value={password}
          onChange={(e) => setPassword(e.target.value)}
        />
        <Button type="submit" onClick={handleLogin} disabled={loading} className="w-full">
          {loading ? '...' : ui.submit}
        </Button>
      </form>
    </div>
  )
}
