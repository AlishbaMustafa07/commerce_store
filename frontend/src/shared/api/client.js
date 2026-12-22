import axios from 'axios'

export const api = axios.create({ baseURL: '/api/v1' })

export function clearSession() {
  ;['access', 'refresh', 'workspace'].forEach((k) => localStorage.removeItem(k))
}

api.interceptors.request.use((config) => {
  const token = localStorage.getItem('access')
  const workspace = localStorage.getItem('workspace')
  if (token) config.headers.Authorization = `Bearer ${token}`
  if (workspace) config.headers['X-Workspace'] = workspace
  return config
})

// When the access token has expired, get a new one once and repeat the request.
let refreshing = null
api.interceptors.response.use(
  (r) => r,
  async (error) => {
    const { config, response } = error
    const canRefresh =
      response?.status === 401 &&
      config &&
      !config._retry &&
      !config.url.startsWith('/auth/') &&
      localStorage.getItem('refresh')
    if (!canRefresh) return Promise.reject(error)
    config._retry = true
    refreshing ??= axios
      .post('/api/v1/auth/refresh/', { refresh: localStorage.getItem('refresh') })
      .then((r) => {
        localStorage.setItem('access', r.data.access)
        if (r.data.refresh) localStorage.setItem('refresh', r.data.refresh)
      })
      .finally(() => {
        refreshing = null
      })
    try {
      await refreshing
    } catch {
      clearSession()
      window.location.assign('/login')
      return Promise.reject(error)
    }
    return api(config)
  },
)

export function errorMessage(err) {
  const d = err?.response?.data
  if (!d) return err?.message || 'Something went wrong.'
  if (typeof d === 'string') return 'The server had a problem. Try again.'
  if (d.detail) return d.detail
  if (Array.isArray(d)) return d.join(' ')
  return Object.entries(d)
    .map(([k, v]) => `${k}: ${[].concat(v).join(' ')}`)
    .join(' · ')
}
