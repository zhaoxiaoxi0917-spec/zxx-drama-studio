const BASE = ''
const PIN_STORAGE_KEY = 'zxx_studio_pin'
const AUTH_TOKEN_KEY = 'zxx_studio_auth_token'
const THEME_STORAGE_KEY = 'zxx_studio_ui_theme'

export const UI_THEME_PRESETS = [
  {
    id: 'zx_ceramic_blue',
    name: 'ZX 冰瓷蓝白（默认）',
    accent_start: '#0A1E5E',
    accent_mid: '#1D4ED8',
    accent_end: '#38BDF8',
    bg_tint: '#EFF6FF',
    gradient_angle: 135,
    gradient_strength: 85,
    glass_blur: 24,
  },
  {
    id: 'zx_deep_cobalt',
    name: '深海钴蓝渐变',
    accent_start: '#0B1739',
    accent_mid: '#2563EB',
    accent_end: '#60A5FA',
    bg_tint: '#E8F1FE',
    gradient_angle: 145,
    gradient_strength: 95,
    glass_blur: 26,
  },
  {
    id: 'zx_aurora_ice',
    name: '极光天青白',
    accent_start: '#0369A1',
    accent_mid: '#0284C7',
    accent_end: '#67E8F9',
    bg_tint: '#ECFEFF',
    gradient_angle: 125,
    gradient_strength: 80,
    glass_blur: 22,
  },
  {
    id: 'zx_nebula_indigo',
    name: '星云靛蓝渐变',
    accent_start: '#1E1B4B',
    accent_mid: '#4338CA',
    accent_end: '#38BDF8',
    bg_tint: '#EEF2FF',
    gradient_angle: 150,
    gradient_strength: 90,
    glass_blur: 24,
  },
]

export function loadStoredTheme() {
  try {
    const raw = localStorage.getItem(THEME_STORAGE_KEY)
    if (raw) {
      return { ...UI_THEME_PRESETS[0], ...JSON.parse(raw) }
    }
  } catch {
    // ignore
  }
  return { ...UI_THEME_PRESETS[0] }
}

export function saveStoredTheme(theme) {
  try {
    localStorage.setItem(THEME_STORAGE_KEY, JSON.stringify(theme))
  } catch {
    // ignore
  }
}

export function applyUiThemeToDom(theme) {
  const t = { ...UI_THEME_PRESETS[0], ...(theme || {}) }
  const root = document.documentElement
  root.style.setProperty('--zx-accent-start', t.accent_start || '#0A1E5E')
  root.style.setProperty('--zx-accent-mid', t.accent_mid || '#1D4ED8')
  root.style.setProperty('--zx-accent-end', t.accent_end || '#38BDF8')
  root.style.setProperty('--zx-bg-tint', t.bg_tint || '#EFF6FF')
  root.style.setProperty('--zx-grad-angle', `${Number(t.gradient_angle ?? 135)}deg`)
  root.style.setProperty('--zx-grad-alpha', String(Math.max(0.05, Math.min(0.45, Number(t.gradient_strength ?? 85) / 400))))
  root.style.setProperty('--zx-glass-blur', `${Number(t.glass_blur ?? 24)}px`)
}

export function getStoredPin() {
  try {
    return sessionStorage.getItem(PIN_STORAGE_KEY) || ''
  } catch {
    return ''
  }
}

export function setStoredPin(pin) {
  try {
    if (pin) sessionStorage.setItem(PIN_STORAGE_KEY, pin)
    else sessionStorage.removeItem(PIN_STORAGE_KEY)
  } catch {
    // ignore
  }
}

export function getAuthToken() {
  try {
    return localStorage.getItem(AUTH_TOKEN_KEY) || ''
  } catch {
    return ''
  }
}

export function setAuthToken(token) {
  try {
    if (token) localStorage.setItem(AUTH_TOKEN_KEY, token)
    else localStorage.removeItem(AUTH_TOKEN_KEY)
  } catch {
    // ignore
  }
}

export async function api(path, options = {}) {
  const pin = getStoredPin()
  const token = getAuthToken()
  const isForm = options.body instanceof FormData
  const headers = {
    ...(isForm ? {} : { 'Content-Type': 'application/json' }),
    ...(pin ? { 'X-Studio-Pin': pin } : {}),
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...(options.headers || {}),
  }
  const res = await fetch(`${BASE}${path}`, {
    ...options,
    headers,
  })
  const text = await res.text()
  let data = null
  try {
    data = text ? JSON.parse(text) : null
  } catch {
    data = { detail: text }
  }
  if (!res.ok) {
    const err = new Error(data?.detail || `HTTP ${res.status}`)
    err.status = res.status
    err.pinRequired = Boolean(data?.pin_required)
    throw err
  }
  return data
}

export async function apiUpload(path, formData) {
  return api(path, {
    method: 'POST',
    body: formData,
  })
}

export async function streamSse(path, payload, { onEvent, signal } = {}) {
  const pin = getStoredPin()
  const token = getAuthToken()
  const res = await fetch(`${BASE}${path}`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...(pin ? { 'X-Studio-Pin': pin } : {}),
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify(payload || {}),
    signal,
  })
  if (!res.ok) {
    const text = await res.text()
    let detail = `HTTP ${res.status}`
    try {
      detail = JSON.parse(text)?.detail || detail
    } catch {
      if (text) detail = text
    }
    throw new Error(detail)
  }
  if (!res.body) {
    throw new Error('当前浏览器不支持流式响应')
  }
  const reader = res.body.getReader()
  const decoder = new TextDecoder('utf-8')
  let buffer = ''
  let finalResult = null

  while (true) {
    const { value, done } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    const parts = buffer.split('\n\n')
    buffer = parts.pop() || ''
    for (const block of parts) {
      for (const line of block.split('\n')) {
        const trimmed = line.trim()
        if (!trimmed.startsWith('data:')) continue
        const raw = trimmed.slice(5).trim()
        if (!raw) continue
        let ev
        try {
          ev = JSON.parse(raw)
        } catch {
          continue
        }
        onEvent?.(ev)
        if (ev.event === 'error') {
          throw new Error(ev.message || '流式生成中断')
        }
        if (ev.event === 'complete') {
          finalResult = ev.result
        }
      }
    }
  }
  return finalResult
}

export function imageUrl(localPath) {
  const q = new URLSearchParams({ path: localPath })
  return `/api/files/image?${q.toString()}`
}

export function exportDownloadUrl(projectId, params = {}) {
  const q = new URLSearchParams()
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== '') q.set(k, String(v))
  })
  return `/api/projects/${encodeURIComponent(projectId)}/export?${q.toString()}`
}

export function triggerBrowserDownload(url) {
  const a = document.createElement('a')
  a.href = url
  a.rel = 'noopener'
  document.body.appendChild(a)
  a.click()
  document.body.removeChild(a)
}

export function connectWs(onMessage) {
  const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  const pin = getStoredPin()
  const qs = pin ? `?pin=${encodeURIComponent(pin)}` : ''
  const ws = new WebSocket(`${proto}//${window.location.host}/ws${qs}`)
  ws.onmessage = (ev) => {
    try {
      onMessage(JSON.parse(ev.data))
    } catch {
      // ignore malformed frames
    }
  }
  return ws
}
