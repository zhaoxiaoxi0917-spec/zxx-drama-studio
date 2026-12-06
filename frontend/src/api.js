const BASE = ''
const PIN_STORAGE_KEY = 'zxx_studio_pin'
const AUTH_TOKEN_KEY = 'zxx_studio_auth_token'
const THEME_STORAGE_KEY = 'zxx_studio_ui_theme'
const SAVED_SESSIONS_KEY = 'zxx_studio_saved_sessions'
const BYOK_GEMINI_KEY = 'zxx_studio_byok_gemini_key'

export const ZX_DESIGN_KEYWORDS = [
  'ZX 蓝白 · 光学钴蓝渐变',
  '冰晶玻璃 · 三层冰瓷抬升',
  '柔和网格光晕 · 呼吸感画布',
  '电影工作室高级感 · 精密排版',
  '原版流体雕塑 ZX 恒定锚点',
]

export const UI_THEME_PRESETS = [
  {
    id: 'zx_ceramic_blue',
    preset: 'zx_ceramic_blue',
    name: 'ZX 冰瓷蓝白渐变（默认）',
    mode: 'light',
    accent_start: '#0A1E5E',
    accent_mid: '#1D4ED8',
    accent_end: '#38BDF8',
    bg_tint: '#EDF5FF',
    gradient_angle: 135,
    gradient_strength: 62,
    glass_blur: 24,
  },
  {
    id: 'zx_sky_royal',
    preset: 'zx_sky_royal',
    name: '晴空钴蓝白渐变',
    mode: 'light',
    accent_start: '#0F2A7A',
    accent_mid: '#2563EB',
    accent_end: '#60A5FA',
    bg_tint: '#E6F0FF',
    gradient_angle: 142,
    gradient_strength: 78,
    glass_blur: 26,
  },
  {
    id: 'zx_aurora_ice',
    preset: 'zx_aurora_ice',
    name: '极光天青白渐变',
    mode: 'light',
    accent_start: '#0369A1',
    accent_mid: '#0284C7',
    accent_end: '#67E8F9',
    bg_tint: '#ECFEFF',
    gradient_angle: 125,
    gradient_strength: 68,
    glass_blur: 22,
  },
  {
    id: 'zx_pure_alabaster',
    preset: 'zx_pure_alabaster',
    name: '冰晶轻白极简',
    mode: 'light',
    accent_start: '#1E3A8A',
    accent_mid: '#2563EB',
    accent_end: '#93C5FD',
    bg_tint: '#F8FAFC',
    gradient_angle: 135,
    gradient_strength: 28,
    glass_blur: 20,
  },
  {
    id: 'zx_midnight_dark',
    preset: 'zx_midnight_dark',
    name: '深空午夜蓝暗色 (Dark)',
    mode: 'dark',
    accent_start: '#1D4ED8',
    accent_mid: '#3B82F6',
    accent_end: '#38BDF8',
    bg_tint: '#0F1B38',
    gradient_angle: 145,
    gradient_strength: 72,
    glass_blur: 26,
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
  const strength = Math.max(0, Math.min(100, Number(t.gradient_strength ?? 62)))
  const pct = Math.round(4 + strength * 0.36) // 4% .. 40%
  const softPct = Math.round(2 + strength * 0.22) // 2% .. 24%

  root.setAttribute('data-zx-mode', t.mode === 'dark' ? 'dark' : 'light')

  // Update canonical Design Tokens (--zx-blue-*, --zx-white-*, --zx-grad-*)
  root.style.setProperty('--zx-blue-900', t.accent_start || '#0A1E5E')
  root.style.setProperty('--zx-blue-600', t.accent_mid || '#1D4ED8')
  root.style.setProperty('--zx-blue-400', t.accent_end || '#38BDF8')
  root.style.setProperty('--zx-white-ice', t.bg_tint || '#EDF5FF')

  // Update aliases for seamless compatibility
  root.style.setProperty('--zx-accent-start', t.accent_start || '#0A1E5E')
  root.style.setProperty('--zx-accent-mid', t.accent_mid || '#1D4ED8')
  root.style.setProperty('--zx-accent-end', t.accent_end || '#38BDF8')
  root.style.setProperty('--zx-bg-tint', t.bg_tint || '#EDF5FF')

  root.style.setProperty('--zx-grad-angle', `${Number(t.gradient_angle ?? 135)}deg`)
  root.style.setProperty('--zx-grad-pct', `${pct}%`)
  root.style.setProperty('--zx-grad-soft-pct', `${softPct}%`)
  root.style.setProperty('--zx-glass-blur', `${Number(t.glass_blur ?? 24)}px`)
}

export function loadSavedAccountSessions() {
  try {
    const raw = localStorage.getItem(SAVED_SESSIONS_KEY)
    if (!raw) return []
    const parsed = JSON.parse(raw)
    return Array.isArray(parsed) ? parsed : []
  } catch {
    return []
  }
}

export function rememberAccountSession(user, token) {
  if (!user || !token) return
  try {
    const cur = loadSavedAccountSessions().filter((s) => s.id !== user.id && s.email !== user.email)
    const next = [
      {
        id: user.id,
        display_name: user.display_name,
        username: user.username || '',
        email: user.email,
        google_email: user.google_email || '',
        role: user.role || (user.is_admin ? 'admin' : 'member'),
        is_admin: Boolean(user.is_admin || user.role === 'admin'),
        avatar_color: user.avatar_color || '#1D4ED8',
        token,
      },
      ...cur,
    ].slice(0, 8)
    localStorage.setItem(SAVED_SESSIONS_KEY, JSON.stringify(next))
  } catch {
    // ignore
  }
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

export const getStoredAuthToken = getAuthToken
export const setStoredAuthToken = setAuthToken

export function getSessionByokKey() {
  try {
    return (sessionStorage.getItem(BYOK_GEMINI_KEY) || '').trim()
  } catch {
    return ''
  }
}

export function setSessionByokKey(key) {
  try {
    const clean = (key || '').trim()
    if (clean) sessionStorage.setItem(BYOK_GEMINI_KEY, clean)
    else sessionStorage.removeItem(BYOK_GEMINI_KEY)
  } catch {
    // ignore
  }
}

export async function api(path, options = {}) {
  const pin = getStoredPin()
  const token = getAuthToken()
  const byokKey = getSessionByokKey()
  const isForm = options.body instanceof FormData
  const headers = {
    ...(isForm ? {} : { 'Content-Type': 'application/json' }),
    ...(pin ? { 'X-Studio-Pin': pin } : {}),
    ...(token ? { Authorization: `Bearer ${token}`, 'X-Studio-Token': token } : {}),
    ...(byokKey ? { 'X-Gemini-Api-Key': byokKey } : {}),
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
    const err = new Error(data?.detail || data?.message || `HTTP ${res.status}`)
    err.status = res.status
    err.pinRequired = Boolean(data?.pin_required)
    err.data = data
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
  const byokKey = getSessionByokKey()
  const res = await fetch(`${BASE}${path}`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...(pin ? { 'X-Studio-Pin': pin } : {}),
      ...(token ? { Authorization: `Bearer ${token}`, 'X-Studio-Token': token } : {}),
      ...(byokKey ? { 'X-Gemini-Api-Key': byokKey } : {}),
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
  if (!localPath) return ''
  if (localPath.startsWith('blob:') || localPath.startsWith('data:') || localPath.startsWith('http')) {
    return localPath
  }
  const q = new URLSearchParams({ path: localPath })
  return `/api/files/image?${q.toString()}`
}

export function audioUrl(localPath) {
  if (!localPath) return ''
  if (localPath.startsWith('blob:') || localPath.startsWith('data:') || localPath.startsWith('http')) {
    return localPath
  }
  const q = new URLSearchParams({ path: localPath })
  return `/api/files/audio?${q.toString()}`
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

/* ---------- Authoritative Backend Route Helpers (Aligned with backend/main.py) ---------- */

// 1. LAN zxxdrama & Antigravity IDE
export const fetchLanStatus = () => api('/api/lan/status')
export const checkLanHosts = () => api('/api/lan/check-hosts')
export const restartLanBroadcast = () => api('/api/lan/restart', { method: 'POST' })
export const fetchAntigravityPluginStatus = () => api('/api/antigravity/plugin-status')
export const installAntigravityPlugin = () => api('/api/antigravity/install-plugin', { method: 'POST' })

// 2. Auth, Google Login, Custom Profile & Admin RBAC
export const fetchAuthMe = () => api('/api/auth/me')
export const discoverLocalGoogle = () => api('/api/auth/google/discover')
export const loginWithGoogle = (payload) =>
  api('/api/auth/google', { method: 'POST', body: JSON.stringify(payload) })
export const registerStudioAccount = (payload) =>
  api('/api/auth/register', { method: 'POST', body: JSON.stringify(payload) })
export const loginStudioLocal = (payload) =>
  api('/api/auth/login', { method: 'POST', body: JSON.stringify(payload) })
export const logoutStudioAccount = () => api('/api/auth/logout', { method: 'POST' })
export const updateStudioProfile = (payload) =>
  api('/api/auth/profile', { method: 'PUT', body: JSON.stringify(payload) })
export const switchDemoRole = (role) =>
  api('/api/auth/switch-demo-role', { method: 'POST', body: JSON.stringify({ role }) })
export const fetchKnowledgeIndex = () => api('/api/knowledge/index')
export const invokeAdminThinkingSkill = (payload) =>
  api('/api/knowledge/invoke-skill', { method: 'POST', body: JSON.stringify(payload) })

// 3. Gemini 4, Simulated Reasoning & Multimodal Quick Studio
export const diagnoseLlmProvider = (payload) =>
  api('/api/llm/diagnose', { method: 'POST', body: JSON.stringify(payload) })
export const runQuickStudio = (projectId, payload) =>
  api(`/api/projects/${encodeURIComponent(projectId || '_quick')}/quick-studio/run`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
export const streamQuickStudio = (projectId, payload, opts) =>
  streamSse(`/api/projects/${encodeURIComponent(projectId || '_quick')}/stream/quick-studio/run`, payload, opts)
export const applyReviewPolish = (projectId, payload) =>
  api(`/api/projects/${encodeURIComponent(projectId || '_quick')}/quick-studio/apply-review`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })

// 4. Universal API Hub (chat|video|image|audio|custom), Async Task Polling, Skill Builder & Xiaoice 01/10/11/12
export const fetchPlatforms = (apiKind = '') =>
  api(`/api/platforms${apiKind ? `?api_kind=${encodeURIComponent(apiKind)}` : ''}`)
export const fetchPlatformTemplates = (apiKind = '') =>
  api(`/api/platforms/templates${apiKind ? `?api_kind=${encodeURIComponent(apiKind)}` : ''}`)
export const savePlatformConnector = (payload) =>
  api('/api/platforms', { method: 'POST', body: JSON.stringify(payload) })
export const testPlatformConnector = (platformId, payload) =>
  api(platformId ? `/api/platforms/${encodeURIComponent(platformId)}/test` : '/api/platforms/test', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
export const invokePlatformConnector = (platformId, payload) =>
  api(`/api/platforms/${encodeURIComponent(platformId)}/invoke-api`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
export const pollAsyncPlatformTask = (platformId, payload) =>
  api(platformId ? `/api/platforms/${encodeURIComponent(platformId)}/poll-task` : '/api/platforms/poll-task', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
export const fetchInstalledReferenceSkills = () => api('/api/automation/installed-skills')
export const fetchInstalledReferenceSkillDetail = (skillId) =>
  api(`/api/automation/installed-skills/${encodeURIComponent(skillId)}`)
export const buildAutomatedSkillRecipe = (payload) =>
  api('/api/automation/recipes/build', { method: 'POST', body: JSON.stringify(payload) })
export const runAutomatedSkillRecipe = (recipeId, payload) =>
  api(`/api/automation/recipes/${encodeURIComponent(recipeId)}/run`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })

// 5. Xiaoice 01/10/11/12 Batch Workflow
export const fetchXiaoiceWorkflowOverview = (projectId = '') =>
  api(`/api/xiaoice/workflow/overview${projectId ? `?project_id=${encodeURIComponent(projectId)}` : ''}`)
export const compileXiaoiceBatch = (payload) =>
  api('/api/xiaoice/workflow/compile-batch', { method: 'POST', body: JSON.stringify(payload) })
export const executeXiaoiceBatch = (payload) =>
  api('/api/xiaoice/workflow/execute-batch', { method: 'POST', body: JSON.stringify(payload) })
export const reconcileXiaoiceLedger = (payload) =>
  api('/api/xiaoice/workflow/reconcile', { method: 'POST', body: JSON.stringify(payload) })

// 6. Gemini 3.8 TTS Multi-Speaker Table-Read Audio Preview
export const fetchTtsStatus = () => api('/api/tts/status')
export const fetchSegmentTableRead = (projectId, segId) =>
  api(`/api/projects/${encodeURIComponent(projectId)}/segments/${encodeURIComponent(segId)}/table-read`)
export const generateSegmentTableRead = (projectId, segId, payload) =>
  api(`/api/projects/${encodeURIComponent(projectId)}/segments/${encodeURIComponent(segId)}/table-read`, {
    method: 'POST',
    body: JSON.stringify(payload || {}),
  })
export const saveProjectVoiceCast = (projectId, voiceMap) =>
  api(`/api/projects/${encodeURIComponent(projectId)}/tts/voice-cast`, {
    method: 'PUT',
    body: JSON.stringify({ voice_map: voiceMap || {} }),
  })
