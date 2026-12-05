import React, { useEffect, useState } from 'react'
import {
  User,
  ShieldCheck,
  LogOut,
  X,
  CheckCircle2,
  UserPlus,
  LogIn,
  Chrome,
  Sparkles,
  Users,
  Save,
} from 'lucide-react'
import { api, setAuthToken } from '../api'

const AVATAR_COLORS = ['#0A1E5E', '#1D4ED8', '#2563EB', '#0284C7', '#0EA5E9', '#4F46E5', '#0D9488']

export default function AccountModal({
  open,
  onClose,
  user,
  googleBridge,
  authSummary,
  onAuthChanged,
}) {
  const [tab, setTab] = useState(user ? 'profile' : 'google')
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')

  // Google quick link form
  const [gEmail, setGEmail] = useState('')
  const [gName, setGName] = useState('')
  const [gIdToken, setGIdToken] = useState('')

  // Local login form
  const [loginId, setLoginId] = useState('')
  const [loginPw, setLoginPw] = useState('')

  // Register form
  const [regName, setRegName] = useState('')
  const [regEmail, setRegEmail] = useState('')
  const [regPw, setRegPw] = useState('')
  const [regGoogle, setRegGoogle] = useState('')
  const [regColor, setRegColor] = useState('#1D4ED8')
  const [regBio, setRegBio] = useState('')

  // Profile edit form
  const [profName, setProfName] = useState(user?.display_name || '')
  const [profGoogle, setProfGoogle] = useState(user?.google_email || '')
  const [profColor, setProfColor] = useState(user?.avatar_color || '#1D4ED8')
  const [profBio, setProfBio] = useState(user?.bio || '')

  // Admin user list
  const [usersList, setUsersList] = useState([])

  useEffect(() => {
    if (!open) return
    setMsg('')
    setErr('')
    if (user) {
      setTab('profile')
      setProfName(user.display_name || '')
      setProfGoogle(user.google_email || '')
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

  async function submitGoogleLogin(e) {
    e.preventDefault()
    setBusy(true)
    setErr('')
    setMsg('')
    try {
      const res = await api('/api/auth/google', {
        method: 'POST',
        body: JSON.stringify({
          google_email: gEmail,
          display_name: gName,
          id_token: gIdToken,
          provider_mode: gIdToken.trim() ? 'google_oauth_id_token' : 'antigravity_google',
        }),
      })
      setAuthToken(res.token)
      setMsg(`已使用 Google 账号「${res.user.display_name}」登录（角色：${res.user.is_admin ? '管理员' : '成员'}）`)
      onAuthChanged?.(res.user)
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
      setAuthToken(res.token)
      setMsg(`欢迎回来，${res.user.display_name}`)
      onAuthChanged?.(res.user)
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
          display_name: regName,
          email: regEmail,
          password: regPw,
          google_email: regGoogle,
          avatar_color: regColor,
          bio: regBio,
        }),
      })
      setAuthToken(res.token)
      setMsg(`账号「${res.user.display_name}」创建成功！当前角色：${res.user.is_admin ? '管理员（拥有 Skill 与影视知识库管理权限）' : '普通成员'}`)
      onAuthChanged?.(res.user)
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
          display_name: profName,
          google_email: profGoogle,
          avatar_color: profColor,
          bio: profBio,
        }),
      })
      setMsg('账号名称与资料已更新')
      onAuthChanged?.(res.user)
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
      setMsg('已安全退出登录')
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
      setMsg(`已将「${res.user.display_name}」权限调整为：${res.user.is_admin ? '管理员' : '普通成员'}`)
    } catch (e2) {
      setErr(e2.message)
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4 backdrop-blur-sm">
      <div className="studio-panel w-full max-w-xl rounded-2xl p-5 space-y-4 max-h-[90vh] overflow-y-auto">
        <div className="flex items-center justify-between border-b border-slate-100 pb-3">
          <div className="flex items-center gap-2">
            <div
              className="flex h-8 w-8 items-center justify-center rounded-xl text-xs font-bold text-white shadow-sm"
              style={{ background: user?.avatar_color || 'linear-gradient(135deg,#0A1E5E,#1D4ED8,#38BDF8)' }}
            >
              {user ? (user.display_name || 'Z')[0].toUpperCase() : 'ZX'}
            </div>
            <div>
              <h3 className="text-sm font-bold text-slate-900">
                {user ? `${user.display_name} · 账号与权限中心` : '登录 Google / 创建个人制片账号'}
              </h3>
              <p className="text-[11px] text-slate-500">
                绑定 Google / Antigravity Gemini 4 推理额度 · 自定义账号名称 · 管理员独享 Skill 与影视知识库权限
              </p>
            </div>
          </div>
          <button type="button" onClick={onClose} className="btn-ceramic rounded-lg p-1.5">
            <X className="h-4 w-4" />
          </button>
        </div>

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
              <User className="h-3.5 w-3.5" /> 我的资料
            </button>
          )}
          <button
            type="button"
            onClick={() => setTab('google')}
            className={`flex items-center gap-1.5 rounded-xl px-3 py-1.5 text-xs font-semibold ${
              tab === 'google' ? 'btn-sapphire' : 'btn-ceramic'
            }`}
          >
            <Chrome className="h-3.5 w-3.5" /> Google / Gemini 4 登录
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
          <button
            type="button"
            onClick={() => setTab('register')}
            className={`flex items-center gap-1.5 rounded-xl px-3 py-1.5 text-xs font-semibold ${
              tab === 'register' ? 'btn-sapphire' : 'btn-ceramic'
            }`}
          >
            <UserPlus className="h-3.5 w-3.5" /> 创建自定义账号
          </button>
          {user?.is_admin && (
            <button
              type="button"
              onClick={() => setTab('users')}
              className={`flex items-center gap-1.5 rounded-xl px-3 py-1.5 text-xs font-semibold ${
                tab === 'users' ? 'btn-sapphire' : 'btn-ceramic'
              }`}
            >
              <Users className="h-3.5 w-3.5" /> 管理员权限管理
            </button>
          )}
        </div>

        {msg && <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-3.5 py-2 text-xs text-emerald-800">{msg}</div>}
        {err && <div className="rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2 text-xs text-rose-800">{err}</div>}

        {/* Tab: Google / Antigravity Login */}
        {tab === 'google' && (
          <form onSubmit={submitGoogleLogin} className="space-y-3 text-xs">
            <div className="zx-gradient-hero rounded-xl p-3.5 space-y-1.5">
              <div className="flex items-center justify-between">
                <span className="flex items-center gap-1.5 font-semibold text-blue-900">
                  <Sparkles className="h-3.5 w-3.5 text-blue-600" /> 本机 Antigravity Google / Gemini 4 联动状态
                </span>
                <span className={`rounded-full px-2 py-0.5 font-mono text-[10px] font-bold ${
                  googleBridge?.agy_available ? 'bg-emerald-100 text-emerald-800' : 'bg-amber-100 text-amber-800'
                }`}>
                  {googleBridge?.agy_available ? 'Gemini 4 额度在线' : '待检测'}
                </span>
              </div>
              <p className="text-[11px] text-slate-600">
                {googleBridge?.summary || '输入您的 Google 邮箱并设置显示名称，即刻登录并绑定本机 Antigravity Gemini 4 推理会话。'}
              </p>
              {!authSummary?.has_accounts && (
                <div className="text-[11px] font-medium text-blue-700">
                  提示：当前为首次建档，第一个登录/创建的账号将自动获得【管理员】权限（可管理思考 Skill 与影视知识库）。
                </div>
              )}
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label className="font-medium text-slate-700">Google 邮箱 *</label>
                <input
                  type="email"
                  required
                  value={gEmail}
                  onChange={(e) => setGEmail(e.target.value)}
                  placeholder="yourname@gmail.com"
                  className="input-ceramic mt-1 w-full rounded-lg px-3 py-2"
                />
              </div>
              <div>
                <label className="font-medium text-slate-700">工作台显示名称</label>
                <input
                  value={gName}
                  onChange={(e) => setGName(e.target.value)}
                  placeholder="例如：赵小惜（总导演）"
                  className="input-ceramic mt-1 w-full rounded-lg px-3 py-2"
                />
              </div>
            </div>

            <div>
              <label className="font-medium text-slate-600">可选：Google OAuth ID Token（若已配置外部 OAuth 登录）</label>
              <input
                value={gIdToken}
                onChange={(e) => setGIdToken(e.target.value)}
                placeholder="留空则直接绑定本机 Antigravity Google 登录态"
                className="input-ceramic mt-1 w-full rounded-lg px-3 py-2 font-mono text-[11px]"
              />
            </div>

            <button type="submit" disabled={busy} className="btn-sapphire w-full rounded-xl py-2.5 text-xs font-semibold">
              {busy ? '正在登录...' : '使用 Google / Antigravity 账号一键登录'}
            </button>
          </form>
        )}

        {/* Tab: Local Login */}
        {tab === 'login' && (
          <form onSubmit={submitLocalLogin} className="space-y-3 text-xs">
            <div>
              <label className="font-medium text-slate-700">账号邮箱 / 名称</label>
              <input
                required
                value={loginId}
                onChange={(e) => setLoginId(e.target.value)}
                placeholder="邮箱或用户名"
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

        {/* Tab: Register */}
        {tab === 'register' && (
          <form onSubmit={submitRegister} className="space-y-3 text-xs">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label className="font-medium text-slate-700">自定义账号名称 *</label>
                <input
                  required
                  value={regName}
                  onChange={(e) => setRegName(e.target.value)}
                  placeholder="例如：赵小惜 / 制片A组"
                  className="input-ceramic mt-1 w-full rounded-lg px-3 py-2"
                />
              </div>
              <div>
                <label className="font-medium text-slate-700">登录账号 / 邮箱 *</label>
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
                  placeholder="输入密码"
                  className="input-ceramic mt-1 w-full rounded-lg px-3 py-2"
                />
              </div>
              <div>
                <label className="font-medium text-slate-700">绑定 Google 邮箱（可选）</label>
                <input
                  type="email"
                  value={regGoogle}
                  onChange={(e) => setRegGoogle(e.target.value)}
                  placeholder="用于关联 Gemini 4 账号"
                  className="input-ceramic mt-1 w-full rounded-lg px-3 py-2"
                />
              </div>
            </div>

            <div>
              <label className="font-medium text-slate-700">头像徽标色</label>
              <div className="mt-1.5 flex items-center gap-2">
                {AVATAR_COLORS.map((c) => (
                  <button
                    key={c}
                    type="button"
                    onClick={() => setRegColor(c)}
                    className={`h-6 w-6 rounded-full border-2 ${regColor === c ? 'border-slate-900 scale-110' : 'border-white'}`}
                    style={{ backgroundColor: c }}
                  />
                ))}
              </div>
            </div>

            <div>
              <label className="font-medium text-slate-700">个人简介 / 岗位备注</label>
              <input
                value={regBio}
                onChange={(e) => setRegBio(e.target.value)}
                placeholder="例如：总导演 / 分镜编剧 / 资产美术"
                className="input-ceramic mt-1 w-full rounded-lg px-3 py-2"
              />
            </div>

            <button type="submit" disabled={busy} className="btn-sapphire w-full rounded-xl py-2.5 text-xs font-semibold">
              {busy ? '创建中...' : '创建账号并立即进入工作台'}
            </button>
          </form>
        )}

        {/* Tab: Profile Edit */}
        {tab === 'profile' && user && (
          <form onSubmit={submitProfileUpdate} className="space-y-3 text-xs">
            <div className="surface-recessed flex items-center justify-between rounded-xl px-3.5 py-2.5">
              <div className="flex items-center gap-2">
                <ShieldCheck className={`h-4 w-4 ${user.is_admin ? 'text-blue-600' : 'text-slate-400'}`} />
                <div>
                  <div className="font-semibold text-slate-800">
                    当前角色：{user.is_admin ? '系统管理员（可调用、修改与新增 Skill & 影视知识库）' : '普通成员（仅可使用前台创作与导出）'}
                  </div>
                  <div className="font-mono text-[10px] text-slate-500">账号 ID: {user.email}</div>
                </div>
              </div>
              <button
                type="button"
                onClick={handleLogout}
                className="btn-ceramic flex items-center gap-1 rounded-lg px-2.5 py-1 text-[11px] text-rose-600"
              >
                <LogOut className="h-3 w-3" /> 退出
              </button>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label className="font-medium text-slate-700">账号名称</label>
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
            </div>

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
              <div className="mt-1.5 flex items-center gap-2">
                {AVATAR_COLORS.map((c) => (
                  <button
                    key={c}
                    type="button"
                    onClick={() => setProfColor(c)}
                    className={`h-6 w-6 rounded-full border-2 ${profColor === c ? 'border-slate-900 scale-110' : 'border-white'}`}
                    style={{ backgroundColor: c }}
                  />
                ))}
              </div>
            </div>

            <button type="submit" disabled={busy} className="btn-sapphire flex w-full items-center justify-center gap-1.5 rounded-xl py-2.5 text-xs font-semibold">
              <Save className="h-3.5 w-3.5" /> {busy ? '保存中...' : '保存个人资料修改'}
            </button>
          </form>
        )}

        {/* Tab: Admin Users Management */}
        {tab === 'users' && user?.is_admin && (
          <div className="space-y-2.5 text-xs">
            <div className="text-[11px] text-slate-500">
              仅管理员可调用、修改或新增思考 Skill 与影视知识库。您可在此授予或收回其他成员的管理员身份。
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
                        {u.display_name}
                        <span className={`rounded px-1.5 py-0.5 text-[10px] font-bold ${
                          u.is_admin ? 'bg-blue-100 text-blue-700' : 'bg-slate-100 text-slate-600'
                        }`}>
                          {u.is_admin ? '管理员' : '成员'}
                        </span>
                      </div>
                      <div className="font-mono text-[10px] text-slate-500">
                        {u.email}{u.google_email ? ` · Google: ${u.google_email}` : ''}
                      </div>
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() => toggleUserRole(u)}
                    className="btn-ceramic rounded-lg px-2.5 py-1 text-[11px] font-medium"
                  >
                    {u.is_admin ? '降为成员' : '设为管理员'}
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
