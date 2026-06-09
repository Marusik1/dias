const TOKEN_KEY = 'session_token'

export const getAuthToken = () => sessionStorage.getItem(TOKEN_KEY) || ''

export const setAuthToken = (token: string) => {
  if (!token) return
  sessionStorage.setItem(TOKEN_KEY, token)
  localStorage.removeItem(TOKEN_KEY)
}

export const clearAuthToken = () => {
  sessionStorage.removeItem(TOKEN_KEY)
  localStorage.removeItem(TOKEN_KEY)
}
