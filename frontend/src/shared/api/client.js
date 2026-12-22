import axios from 'axios'

export const api = axios.create({ baseURL: '/api/v1' })

api.interceptors.request.use((config) => {
  const token = localStorage.getItem('access')
  const workspace = localStorage.getItem('workspace')
  if (token) config.headers.Authorization = `Bearer ${token}`
  if (workspace) config.headers['X-Workspace'] = workspace
  return config
})
