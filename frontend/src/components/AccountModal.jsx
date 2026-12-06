import React, { useEffect, useState } from 'react'
import {
  User,
  ShieldCheck,
  LogOut,
  X,
  UserPlus,
  LogIn,
  Chrome,
  Sparkles,
  Users,
  Save,
  ArrowRightLeft,
  KeyRound,
  CheckCircle2,
} from 'lucide-react'
import {
  api,
  loadSavedAccountSessions,
  rememberAccountSession,
  setAuthToken,
} from '../api'

const AVATAR_COLORS = ['#0A1E5E', '#1D4ED8', '#2563EB', '#0284C7', '#0EA5E9', '#4F46E5', '#0D9488']

export default function AccountModal({
  open,
  onClose,
  user,
  googleBridge,
  authSummary,
  uiTheme,
  onAuthChanged,
}) {
  const [tab, setTab] = useState(user ? 'profile' : 'google')
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')

  // Discovered local Google accounts
  const [discoveredGoogle, setDiscoveredGoogle] = useState(null)

  // Google login form
  const [gEmail, setGEmail] = useState('')
  const [gName, setGName] = useState('')
  const [gAccessToken, setGAccessToken] = useState('')
  const [gIdToken, setGIdToken] = useState('')
  const [gClientId, setGClientId] = useState('')
  const [showOAuthAdvanced, setShowOAuthAdvanced] = useState(false)

  // Local login form
  const [loginId, setLoginId] = useState('')
  const [loginPw, setLoginPw] = useState('')

  // Register custom account form
  const [regUsername, setRegUsername] = useState('')
  const [regName, setRegName] = useState('')
  const [regEmail, setRegEmail] = useState('')
  const [regPw, setRegPw] = useState('')
  const [regGoogle, setRegGoogle] = useState('')
  const [regRole, setRegRole] = useState('admin')
  const [regAvatarUrl, setRegAvatarUrl] = useState('')
  const [regColor, setRegColor] = useState('#1D4ED8')
  const [regBio, setRegBio] = useState('')

  // Profile edit form
  const [profUsername, setProfUsername] = useState(user?.username || '')
  const [profName, setProfName] = useState(user?.display_name || '')
  const [profGoogle, setProfGoogle] = useState(user?.google_email || '')
  const [profAvatarUrl, setProfAvatarUrl] = useState(user?.avatar_url || '')
  const [profColor, setProfColor] = useState(user?.avatar_color || '#1D4ED8')
  const [profBio, setProfBio] = useState(user?.bio || '')

  // Admin user list & saved local switcher sessions
  const [usersList, setUsersList] = useState([])
  const [savedSessions, setSavedSessions] = useState([])

  useEffect(() => {
    if (!open) return
    setMsg('')
    setErr('')
    setSavedSessions(loadSavedAccountSessions())
    setGClientId(googleBridge?.oauth_client_id || authSummary?.google_oauth_client_id || '')

    api('/api/auth/google/discover')
      .then((r) => {
        setDiscoveredGoogle(r)
        const autoEmail = r?.local_email || r?.detected_accounts?.[0]?.email || googleBridge?.local_email || ''
        if (autoEmail && !gEmail) setGEmail(autoEmail)
      })
      .catch(() => {
        const fallbackEmail = googleBridge?.local_email || googleBridge?.detected_accounts?.[0]?.email || ''
        if (fallbackEmail && !gEmail) setGEmail(fallbackEmail)
      })

    if (user) {
      setTab('profile')
      setProfUsername(user.username || '')
      setProfName(user.display_name || '')
      setProfGoogle(user.google_email || '')
      setProfAvatarUrl(user.avatar_url || '')
      setProfColor(user.avatar_color || '#1D4ED8')
      setProfBio(user.bio || '')
      if (user.is_admin) {
        api('/api/auth/users')
          .then((r) => setUsersList(r.users || []))
          .catch(() => {})
      }
    } else {
      setTab('google')
    }
  }, [open, user])

  if (!open) return null

  const detectedAccounts =
    discoveredGoogle?.detected_accounts ||
    googleBridge?.detected_accounts ||
    (googleBridge?.local_email ? [{ email: googleBridge.local_email, source: 'local_mac' }] : [])

  function finalizeLogin(res, customMsg) {
    if (res?.token) {
      setAuthToken(res.token)
      rememberAccountSession(res.user, res.token)
      setSavedSessions(loadSavedAccountSessions())
    }
    setMsg(
      customMsg ||
        `已登录「${res?.user?.display_name || '制片账号'}」（权限：${res?.user?.is_admin ? '管理员 Admin' : '普通成员 Member'}）`
    )
    onAuthChanged?.(res?.user || null)
  }

  async function quickOneClickLocalGoogle(targetEmail = '', targetName = '') {
    setBusy(true)
    setErr('')
    setMsg('')
    try {
      const res = await api('/api/auth/google', {
        method: 'POST',
        body: JSON.stringify({
          google_email: targetEmail || gEmail.trim(),
          display_name: targetName || gName.trim(),
          access_token: gAccessToken.trim(),
          id_token: gIdToken.trim(),
          provider_mode: gIdToken.trim()
            ? 'google_oauth_id_token'
            : gAccessToken.trim()
            ? 'google_oauth_access_token'
            : 'local_google_auto',
        }),
      })
      finalizeLogin(
        res,
        `Google 账号「${res.user.google_email || res.user.display_name}」已直连成功！角色：${
          res.user.is_admin ? '管理员 Admin' : '普通成员 Member'
        }`
      )
    } catch (e2) {
      setErr(e2.message)
    } finally {
      setBusy(false)
    }
  }

  async function submitGoogleLogin(e) {
    e.preventDefault()
    await quickOneClickLocalGoogle(gEmail.trim(), gName.trim())
  }

  async function saveOAuthClientId() {
    setBusy(true)
    setErr('')
    try {
      await api('/api/auth/google-config', {
        method: 'PUT',
        body: JSON.stringify({ client_id: gClientId.trim() }),
      })
      setMsg('已保存 Google OAuth Client ID 配置')
    } catch (e2) {
      setErr(e2.message)
    } finally {
      setBusy(false)
    }
  }

  async function submitLocalLogin(e) {
    e.preventDefault()
    setBusy(true)
    setErr('')
    setMsg('')
    try {
      const res = await api('/api/auth/login', {
        method: 'POST',
        body: JSON.stringify({ identifier: loginId, password: loginPw }),
      })
      finalizeLogin(res, `欢迎回来，${res.user.display_name}`)
    } catch (e2) {
      setErr(e2.message)
    } finally {
      setBusy(false)
    }
  }

  async function submitRegister(e) {
    e.preventDefault()
    setBusy(true)
    setErr('')
    setMsg('')
    try {
      const res = await api('/api/auth/register', {
        method: 'POST',
        body: JSON.stringify({
          username: regUsername.trim(),
          display_name: regName.trim(),
          email: regEmail.trim(),
          password: regPw,
          google_email: regGoogle.trim(),
          role: regRole,
          avatar_url: regAvatarUrl.trim(),
          avatar_color: regColor,
          bio: regBio.trim(),
          ui_theme: uiTheme,
        }),
      })
      finalizeLogin(
        res,
        `自定义账号「${res.user.display_name}」创建成功！当前身份：${
          res.user.is_admin ? '管理员 Admin（可调用/增改思考 Skill 与影视知识库）' : '普通成员 Member'
        }`
      )
    } catch (e2) {
      setErr(e2.message)
    } finally {
      setBusy(false)
    }
  }

  async function submitProfileUpdate(e) {
    e.preventDefault()
    setBusy(true)
    setErr('')
    setMsg('')
    try {
      const res = await api('/api/auth/profile', {
        method: 'PATCH',
        body: JSON.stringify({
          username: profUsername.trim(),
          display_name: profName.trim(),
          google_email: profGoogle.trim(),
          avatar_url: profAvatarUrl.trim(),
          avatar_color: profColor,
          bio: profBio.trim(),
        }),
      })
      setMsg('账号名称、绑定 Google 邮箱与个人资料已保存更新')
      onAuthChanged?.(res.user)
    } catch (e2) {
      setErr(e2.message)
    } finally {
      setBusy(false)
    }
  }

  async function quickSwitchRole(targetRole) {
    setBusy(true)
    setErr('')
    setMsg('')
    try {
      // Try dedicated backend demo/role switcher first
      const res = await api('/api/auth/switch-demo-role', {
        method: 'POST',
        body: JSON.stringify({ role: targetRole }),
      })
      finalizeLogin(
        res,
        `已快速切换至「${res.user.display_name}」（${
          res.user.is_admin ? '管理员 Admin · 解锁思考 Skill 与影视知识库' : '普通成员 Member · 受限权限验证态'
        }）`
      )
    } catch {
      // Fallback: check saved sessions or auto-register demo account
      const existing = savedSessions.find((s) =>
        targetRole === 'admin' ? s.is_admin || s.role === 'admin' : !s.is_admin && s.role !== 'admin'
      )
      if (existing?.token) {
        setAuthToken(existing.token)
        try {
          const me = await api('/api/auth/me')
          if (me?.user) {
            setMsg(`已切换至已保存账号「${me.user.display_name}」`)
            onAuthChanged?.(me.user)
            setBusy(false)
            return
          }
        } catch {
          // continue to register fallback
        }
      }
      try {
        const suffix = targetRole === 'admin' ? 'admin' : 'member'
        const res2 = await api('/api/auth/register', {
          method: 'POST',
          body: JSON.stringify({
            username: `studio_${suffix}`,
            display_name: targetRole === 'admin' ? '总导演 · 管理员' : '执行制片 · 普通成员',
            email: `${suffix}@zxxdrama.local`,
            password: `zxx_${suffix}_2026`,
            role: targetRole,
            avatar_color: targetRole === 'admin' ? '#1D4ED8' : '#0284C7',
            bio: targetRole === 'admin' ? '拥有思考 Skill 与影视知识库全量权限' : '前台创作与提示词生成成员账号',
          }),
        }).catch(() =>
          api('/api/auth/login', {
            method: 'POST',
            body: JSON.stringify({
              identifier: `${suffix}@zxxdrama.local`,
              password: `zxx_${suffix}_2026`,
            }),
          })
        )
        finalizeLogin(res2)
      } catch (e3) {
        setErr(`快速切换角色失败：${e3.message}`)
      }
    } finally {
      setBusy(false)
    }
  }

  async function switchSavedSession(sess) {
    if (!sess?.token) return
    setBusy(true)
    setErr('')
    try {
      setAuthToken(sess.token)
      const me = await api('/api/auth/me')
      if (me?.user) {
        setMsg(`已切换账号为「${me.user.display_name}」`)
        onAuthChanged?.(me.user)
      } else {
        throw new Error('会话已过期，请重新登录')
      }
    } catch (e2) {
      setErr(e2.message)
    } finally {
      setBusy(false)
    }
  }

  async function handleLogout() {
    setBusy(true)
    try {
      await api('/api/auth/logout', { method: 'POST' }).catch(() => {})
      setAuthToken('')
      onAuthChanged?.(null)
      setTab('google')
      setMsg('已安全退出当前账号')
    } finally {
      setBusy(false)
    }
  }

  async function toggleUserRole(targetUser) {
    const nextRole = targetUser.role === 'admin' ? 'member' : 'admin'
    setErr('')
    setMsg('')
    try {
      const res = await api(`/api/auth/users/${targetUser.id}/role`, {
        method: 'PATCH',
        body: JSON.stringify({ role: nextRole }),
      })
      setUsersList((prev) => prev.map((u) => (u.id === targetUser.id ? res.user : u)))
      setMsg(`已将「${res.user.display_name}」权限调整为：${res.user.is_admin ? '管理员 Admin' : '普通成员 Member'}`)
      if (user && res.user.id === user.id) {
        onAuthChanged?.(res.user)
      }
    } catch (e2) {
      setErr(e2.message)
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4 backdrop-blur-sm">
      <div className="studio-panel w-full max-w-2xl rounded-2xl p-5 space-y-4 max-h-[92vh] overflow-y-auto">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-slate-200/70 pb-3">
          <div className="flex items-center gap-2.5">
            {user?.avatar_url ? (
              <img
                src={user.avatar_url}
                alt={user.display_name}
                className="h-9 w-9 rounded-xl object-cover shadow-xs"
              />
            ) : (
              <div
                className="flex h-9 w-9 items-center justify-center rounded-xl text-xs font-bold text-white shadow-sm"
                style={{ background: user?.avatar_color || 'linear-gradient(135deg,#0A1E5E,#1D4ED8,#38BDF8)' }}
              >
                {user ? (user.display_name || 'Z')[0].toUpperCase() : 'ZX'}
              </div>
            )}
            <div>
              <div className="flex items-center gap-2">
                <h3 className="text-sm font-bold text-slate-900">
                  {user ? `${user.display_name} · 账号与 Google 权限中心` : 'Google 账号直连 & 自定义制片账号中心'}
                </h3>
                {user && (
                  <span
                    className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${
                      user.is_admin ? 'bg-blue-100 text-blue-800' : 'bg-slate-200 text-slate-700'
                    }`}
                  >
                    {user.is_admin ? '管理员 Admin' : '普通成员 Member'}
                  </span>
                )}
              </div>
              <p className="text-[11px] text-slate-500">
                支持一键登录本机 Google 账号调用 Gemini 4 · 创建专属自定义账号名 · 验证管理员专属 Skill 权限
              </p>
            </div>
          </div>
          <button type="button" onClick={onClose} className="btn-ceramic rounded-lg p-1.5" aria-label="关闭账号窗口">
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Quick Role / Account Switcher Bar */}
        <div className="surface-recessed flex flex-wrap items-center justify-between gap-2 rounded-xl px-3.5 py-2.5 text-xs">
          <div className="flex items-center gap-1.5 text-[11px] font-semibold text-slate-700">
            <ArrowRightLeft className="h-3.5 w-3.5 text-blue-600" />
            <span>快速身份切换（一键验证管理员 vs 普通成员权限）：</span>
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              disabled={busy}
              onClick={() => quickSwitchRole('admin')}
              className={`flex items-center gap-1 rounded-lg px-2.5 py-1 text-[11px] font-semibold transition ${
                user?.is_admin ? 'btn-sapphire' : 'btn-ceramic text-blue-700'
              }`}
            >
              <ShieldCheck className="h-3 w-3" /> 管理员 Admin
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => quickSwitchRole('member')}
              className={`flex items-center gap-1 rounded-lg px-2.5 py-1 text-[11px] font-semibold transition ${
                user && !user.is_admin ? 'btn-sapphire' : 'btn-ceramic text-slate-700'
              }`}
            >
              <User className="h-3 w-3" /> 普通成员 Member
            </button>
          </div>
        </div>

        {/* Saved Sessions Quick Bar */}
        {savedSessions.length > 1 && (
          <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
            <span className="text-slate-500">已登录过的账号：</span>
            {savedSessions.map((s) => (
              <button
                key={s.id || s.email}
                type="button"
                onClick={() => switchSavedSession(s)}
                className={`flex items-center gap-1 rounded-full border px-2.5 py-0.5 font-medium ${
                  user?.id === s.id
                    ? 'border-blue-400 bg-blue-50 text-blue-800'
                    : 'border-slate-200 bg-white text-slate-600 hover:border-blue-300'
                }`}
              >
                <span>{s.display_name}</span>
                <span className="text-[9px] opacity-75">({s.is_admin ? 'Admin' : 'Member'})</span>
              </button>
            ))}
          </div>
        )}

        {/* Navigation Pills */}
        <div className="flex flex-wrap gap-1.5">
          {user && (
            <button
              type="button"
              onClick={() => setTab('profile')}
              className={`flex items-center gap-1.5 rounded-xl px-3 py-1.5 text-xs font-semibold ${
                tab === 'profile' ? 'btn-sapphire' : 'btn-ceramic'
              }`}
            >
              <User className="h-3.5 w-3.5" /> 我的账号资料
            </button>
          )}
          <button
            type="button"
            onClick={() => setTab('google')}
            className={`flex items-center gap-1.5 rounded-xl px-3 py-1.5 text-xs font-semibold ${
              tab === 'google' ? 'btn-sapphire' : 'btn-ceramic'
            }`}
          >
            <Chrome className="h-3.5 w-3.5" /> Google 账号登录
          </button>
          <button
            type="button"
            onClick={() => setTab('register')}
            className={`flex items-center gap-1.5 rounded-xl px-3 py-1.5 text-xs font-semibold ${
              tab === 'register' ? 'btn-sapphire' : 'btn-ceramic'
            }`}
          >
            <UserPlus className="h-3.5 w-3.5" /> 创建自定义账号
          </button>
          <button
            type="button"
            onClick={() => setTab('login')}
            className={`flex items-center gap-1.5 rounded-xl px-3 py-1.5 text-xs font-semibold ${
              tab === 'login' ? 'btn-sapphire' : 'btn-ceramic'
            }`}
          >
            <LogIn className="h-3.5 w-3.5" /> 账号密码登录
          </button>
          {user?.is_admin && (
            <button
              type="button"
              onClick={() => setTab('users')}
              className={`flex items-center gap-1.5 rounded-xl px-3 py-1.5 text-xs font-semibold ${
                tab === 'users' ? 'btn-sapphire' : 'btn-ceramic'
              }`}
            >
              <Users className="h-3.5 w-3.5" /> 团队权限管理
            </button>
          )}
        </div>

        {msg && (
          <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-3.5 py-2 text-xs font-medium text-emerald-800">
            {msg}
          </div>
        )}
        {err && (
          <div className="rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2 text-xs font-medium text-rose-800">
            {err}
          </div>
        )}

        {/* Tab: Google Login */}
        {tab === 'google' && (
          <div className="space-y-3 text-xs">
            <div className="zx-gradient-hero rounded-xl p-4 space-y-2.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="flex items-center gap-1.5 font-bold text-blue-950">
                  <Sparkles className="h-4 w-4 text-blue-600" /> 本机 Google 账号自动发现 &amp; Gemini 4 推理桥接
                </span>
                <span
                  className={`rounded-full px-2.5 py-0.5 font-mono text-[10px] font-bold ${
                    googleBridge?.agy_available ? 'bg-emerald-100 text-emerald-800' : 'bg-blue-100 text-blue-800'
                  }`}
                >
                  {googleBridge?.agy_available
                    ? `Gemini 4 在线${googleBridge.gemini_weekly_remaining ? ` · 余量 ${googleBridge.gemini_weekly_remaining}` : ''}`
                    : '支持本机 Google 一键绑定'}
                </span>
              </div>
              <p className="text-[11px] leading-relaxed text-slate-600">
                可直接一键识别并绑定您电脑已登录的 Google / Antigravity / gcloud 账号，无需手动寻找 API Key 即可调用 Gemini 4 推理模型。
              </p>

              {/* One-Click Local Google Sign-In Button */}
              <div className="flex flex-wrap gap-2 pt-1">
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => quickOneClickLocalGoogle('', gName)}
                  className="btn-sapphire flex items-center gap-1.5 rounded-xl px-4 py-2 text-xs font-bold"
                >
                  <Chrome className="h-4 w-4" />
                  {detectedAccounts.length > 0
                    ? `一键登录本机 Google 账号 (${detectedAccounts[0].email})`
                    : '本机 Google 账号一键免密直连'}
                </button>
                {detectedAccounts.slice(1).map((acc) => (
                  <button
                    key={acc.email}
                    type="button"
                    disabled={busy}
                    onClick={() => quickOneClickLocalGoogle(acc.email, acc.name || gName)}
                    className="btn-ceramic flex items-center gap-1.5 rounded-xl px-3 py-2 text-xs font-semibold text-blue-700"
                  >
                    <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" />
                    登录 {acc.email}
                  </button>
                ))}
              </div>
            </div>

            <form onSubmit={submitGoogleLogin} className="space-y-3">
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div>
                  <label className="font-medium text-slate-700">Google 邮箱（可指定任意 Google 账号）</label>
                  <input
                    type="email"
                    value={gEmail}
                    onChange={(e) => setGEmail(e.target.value)}
                    placeholder="yourname@gmail.com（留空则自动采用本机 Google 账号）"
                    className="input-ceramic mt-1 w-full rounded-lg px-3 py-2"
                  />
                </div>
                <div>
                  <label className="font-medium text-slate-700">自定义工作台显示名称</label>
                  <input
                    value={gName}
                    onChange={(e) => setGName(e.target.value)}
                    placeholder="例如：赵小惜（总导演）"
                    className="input-ceramic mt-1 w-full rounded-lg px-3 py-2"
                  />
                </div>
              </div>

              <div>
                <button
                  type="button"
                  onClick={() => setShowOAuthAdvanced((v) => !v)}
                  className="flex items-center gap-1 text-[11px] font-semibold text-blue-700 hover:underline"
                >
                  <KeyRound className="h-3 w-3" />
                  {showOAuthAdvanced ? '收起高级 OAuth Token / Client ID 配置' : '+ 高级：填入 Google OAuth Access Token / Client ID'}
                </button>
              </div>

              {showOAuthAdvanced && (
                <div className="surface-recessed space-y-2.5 rounded-xl p-3">
                  <div>
                    <label className="text-[11px] font-medium text-slate-600">Google OAuth Access Token（可选，直通 Gemini API）</label>
                    <input
                      type="password"
                      value={gAccessToken}
                      onChange={(e) => setGAccessToken(e.target.value)}
                      placeholder="ya29...."
                      className="input-ceramic mt-1 w-full rounded-lg px-2.5 py-1.5 font-mono text-[11px]"
                    />
                  </div>
                  <div>
                    <label className="text-[11px] font-medium text-slate-600">Google OAuth ID Token JWT（可选）</label>
                    <input
                      value={gIdToken}
                      onChange={(e) => setGIdToken(e.target.value)}
                      placeholder="eyJhbGciOi..."
                      className="input-ceramic mt-1 w-full rounded-lg px-2.5 py-1.5 font-mono text-[11px]"
                    />
                  </div>
                  <div className="flex items-end gap-2">
                    <div className="flex-1">
                      <label className="text-[11px] font-medium text-slate-600">Google OAuth Client ID（管理员配置）</label>
                      <input
                        value={gClientId}
                        onChange={(e) => setGClientId(e.target.value)}
                        placeholder="xxxx.apps.googleusercontent.com"
                        className="input-ceramic mt-1 w-full rounded-lg px-2.5 py-1.5 font-mono text-[11px]"
                      />
                    </div>
                    <button
                      type="button"
                      onClick={saveOAuthClientId}
                      className="btn-ceramic rounded-lg px-3 py-1.5 text-[11px] font-semibold"
                    >
                      保存 Client ID
                    </button>
                  </div>
                </div>
              )}

              <button type="submit" disabled={busy} className="btn-sapphire w-full rounded-xl py-2.5 text-xs font-semibold">
                {busy ? '正在绑定 Google 账号...' : '使用上述 Google 账号登录工作台'}
              </button>
            </form>
          </div>
        )}

        {/* Tab: Register Custom Studio Account */}
        {tab === 'register' && (
          <form onSubmit={submitRegister} className="space-y-3 text-xs">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label className="font-medium text-slate-700">自定义账号标识 (Username)</label>
                <input
                  value={regUsername}
                  onChange={(e) => setRegUsername(e.target.value)}
                  placeholder="例如：zhaoxiaoxi / director_01"
                  className="input-ceramic mt-1 w-full rounded-lg px-3 py-2 font-mono"
                />
              </div>
              <div>
                <label className="font-medium text-slate-700">工作台显示名称 *</label>
                <input
                  required
                  value={regName}
                  onChange={(e) => setRegName(e.target.value)}
                  placeholder="例如：赵小惜 / 制片A组"
                  className="input-ceramic mt-1 w-full rounded-lg px-3 py-2"
                />
              </div>
              <div>
                <label className="font-medium text-slate-700">登录邮箱 / 账号 ID *</label>
                <input
                  required
                  value={regEmail}
                  onChange={(e) => setRegEmail(e.target.value)}
                  placeholder="name@zxxdrama.local"
                  className="input-ceramic mt-1 w-full rounded-lg px-3 py-2"
                />
              </div>
              <div>
                <label className="font-medium text-slate-700">设置密码（≥4位）*</label>
                <input
                  type="password"
                  required
                  minLength={4}
                  value={regPw}
                  onChange={(e) => setRegPw(e.target.value)}
                  placeholder="输入登录密码"
                  className="input-ceramic mt-1 w-full rounded-lg px-3 py-2"
                />
              </div>
              <div>
                <label className="font-medium text-slate-700">绑定 Google 邮箱（关联 Gemini 4）</label>
                <input
                  type="email"
                  value={regGoogle}
                  onChange={(e) => setRegGoogle(e.target.value)}
                  placeholder="yourname@gmail.com"
                  className="input-ceramic mt-1 w-full rounded-lg px-3 py-2"
                />
              </div>
              <div>
                <label className="font-medium text-slate-700">账号权限角色</label>
                <select
                  value={regRole}
                  onChange={(e) => setRegRole(e.target.value)}
                  className="input-ceramic mt-1 w-full rounded-lg px-3 py-2 font-medium"
                >
                  <option value="admin">管理员 Admin（可调用/增改思考 Skill 与影视知识库）</option>
                  <option value="member">普通成员 Member（仅前台创作，禁改核心 Skill）</option>
                </select>
              </div>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label className="font-medium text-slate-700">头像图片 URL（可选）</label>
                <input
                  value={regAvatarUrl}
                  onChange={(e) => setRegAvatarUrl(e.target.value)}
                  placeholder="https://... 留空使用彩色字母徽章"
                  className="input-ceramic mt-1 w-full rounded-lg px-3 py-2 font-mono text-[11px]"
                />
              </div>
              <div>
                <label className="font-medium text-slate-700">头像徽标色</label>
                <div className="mt-2 flex items-center gap-2">
                  {AVATAR_COLORS.map((c) => (
                    <button
                      key={c}
                      type="button"
                      onClick={() => setRegColor(c)}
                      className={`h-6 w-6 rounded-full border-2 transition ${
                        regColor === c ? 'scale-110 border-slate-900' : 'border-white'
                      }`}
                      style={{ backgroundColor: c }}
                    />
                  ))}
                </div>
              </div>
            </div>

            <div>
              <label className="font-medium text-slate-700">岗位 / 创作备注</label>
              <input
                value={regBio}
                onChange={(e) => setRegBio(e.target.value)}
                placeholder="例如：总导演 / 分镜编剧 / 视觉美术指导"
                className="input-ceramic mt-1 w-full rounded-lg px-3 py-2"
              />
            </div>

            <button type="submit" disabled={busy} className="btn-sapphire w-full rounded-xl py-2.5 text-xs font-bold">
              {busy ? '正在创建账号...' : '创建专属账号并进入工作台'}
            </button>
          </form>
        )}

        {/* Tab: Local Login */}
        {tab === 'login' && (
          <form onSubmit={submitLocalLogin} className="space-y-3 text-xs">
            <div>
              <label className="font-medium text-slate-700">账号邮箱 / 自定义账号名 (Username)</label>
              <input
                required
                value={loginId}
                onChange={(e) => setLoginId(e.target.value)}
                placeholder="输入邮箱或自定义账号名"
                className="input-ceramic mt-1 w-full rounded-lg px-3 py-2"
              />
            </div>
            <div>
              <label className="font-medium text-slate-700">密码</label>
              <input
                type="password"
                required
                value={loginPw}
                onChange={(e) => setLoginPw(e.target.value)}
                placeholder="输入登录密码"
                className="input-ceramic mt-1 w-full rounded-lg px-3 py-2"
              />
            </div>
            <button type="submit" disabled={busy} className="btn-sapphire w-full rounded-xl py-2.5 text-xs font-semibold">
              {busy ? '验证中...' : '登录工作台'}
            </button>
          </form>
        )}

        {/* Tab: Profile Edit */}
        {tab === 'profile' && user && (
          <form onSubmit={submitProfileUpdate} className="space-y-3 text-xs">
            <div className="surface-recessed flex flex-wrap items-center justify-between gap-2 rounded-xl px-3.5 py-2.5">
              <div className="flex items-center gap-2">
                <ShieldCheck className={`h-4 w-4 ${user.is_admin ? 'text-blue-600' : 'text-slate-400'}`} />
                <div>
                  <div className="font-semibold text-slate-800">
                    当前权限：
                    {user.is_admin
                      ? '管理员 Admin（拥有思考 Skill 与影视相关知识库调用、修改、新增权限）'
                      : '普通成员 Member（可使用剧本创作与多平台执行，核心思考 Skill 已锁定保护）'}
                  </div>
                  <div className="font-mono text-[10px] text-slate-500">
                    账号: {user.username || user.email}
                    {user.google_email ? ` · 已绑 Google: ${user.google_email}` : ''}
                  </div>
                </div>
              </div>
              <button
                type="button"
                onClick={handleLogout}
                className="btn-ceramic flex items-center gap-1 rounded-lg px-2.5 py-1 text-[11px] font-semibold text-rose-600"
              >
                <LogOut className="h-3 w-3" /> 退出登录
              </button>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label className="font-medium text-slate-700">自定义账号标识 (Username)</label>
                <input
                  value={profUsername}
                  onChange={(e) => setProfUsername(e.target.value)}
                  placeholder="custom_handle"
                  className="input-ceramic mt-1 w-full rounded-lg px-3 py-2 font-mono"
                />
              </div>
              <div>
                <label className="font-medium text-slate-700">显示名称 *</label>
                <input
                  required
                  value={profName}
                  onChange={(e) => setProfName(e.target.value)}
                  className="input-ceramic mt-1 w-full rounded-lg px-3 py-2"
                />
              </div>
              <div>
                <label className="font-medium text-slate-700">绑定 Google 邮箱</label>
                <input
                  type="email"
                  value={profGoogle}
                  onChange={(e) => setProfGoogle(e.target.value)}
                  placeholder="name@gmail.com"
                  className="input-ceramic mt-1 w-full rounded-lg px-3 py-2"
                />
              </div>
              <div>
                <label className="font-medium text-slate-700">头像图片 URL（可选）</label>
                <input
                  value={profAvatarUrl}
                  onChange={(e) => setProfAvatarUrl(e.target.value)}
                  placeholder="https://..."
                  className="input-ceramic mt-1 w-full rounded-lg px-3 py-2 font-mono text-[11px]"
                />
              </div>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label className="font-medium text-slate-700">个人签名 / 岗位</label>
                <input
                  value={profBio}
                  onChange={(e) => setProfBio(e.target.value)}
                  className="input-ceramic mt-1 w-full rounded-lg px-3 py-2"
                />
              </div>
              <div>
                <label className="font-medium text-slate-700">头像徽标色</label>
                <div className="mt-2 flex items-center gap-2">
                  {AVATAR_COLORS.map((c) => (
                    <button
                      key={c}
                      type="button"
                      onClick={() => setProfColor(c)}
                      className={`h-6 w-6 rounded-full border-2 ${
                        profColor === c ? 'scale-110 border-slate-900' : 'border-white'
                      }`}
                      style={{ backgroundColor: c }}
                    />
                  ))}
                </div>
              </div>
            </div>

            <button
              type="submit"
              disabled={busy}
              className="btn-sapphire flex w-full items-center justify-center gap-1.5 rounded-xl py-2.5 text-xs font-semibold"
            >
              <Save className="h-3.5 w-3.5" /> {busy ? '保存中...' : '保存个人账号资料'}
            </button>
          </form>
        )}

        {/* Tab: Admin Users Management */}
        {tab === 'users' && user?.is_admin && (
          <div className="space-y-2.5 text-xs">
            <div className="text-[11px] text-slate-500">
              仅管理员（Admin）可调用、修改或新增「思考用到的 Skill」与「影视相关知识」。您可在此实时调整任意成员的角色权限。
            </div>
            <div className="space-y-2">
              {usersList.map((u) => (
                <div key={u.id} className="studio-card flex items-center justify-between rounded-xl px-3.5 py-2.5">
                  <div className="flex items-center gap-2.5">
                    <span
                      className="flex h-7 w-7 items-center justify-center rounded-lg text-[11px] font-bold text-white"
                      style={{ backgroundColor: u.avatar_color || '#1D4ED8' }}
                    >
                      {(u.display_name || 'U')[0].toUpperCase()}
                    </span>
                    <div>
                      <div className="flex items-center gap-1.5 font-semibold text-slate-900">
                        <span>{u.display_name}</span>
                        <span
                          className={`rounded px-1.5 py-0.5 text-[10px] font-bold ${
                            u.is_admin ? 'bg-blue-100 text-blue-700' : 'bg-slate-100 text-slate-600'
                          }`}
                        >
                          {u.is_admin ? '管理员 Admin' : '普通成员 Member'}
                        </span>
                      </div>
                      <div className="font-mono text-[10px] text-slate-500">
                        {u.username ? `@${u.username} · ` : ''}
                        {u.email}
                        {u.google_email ? ` · Google: ${u.google_email}` : ''}
                      </div>
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() => toggleUserRole(u)}
                    className="btn-ceramic rounded-lg px-2.5 py-1 text-[11px] font-semibold"
                  >
                    {u.is_admin ? '设为普通成员' : '授予管理员'}
                  </button>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
