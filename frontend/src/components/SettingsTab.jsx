import React, { useEffect, useState } from 'react'
import {
  CheckCircle2,
  Globe,
  KeyRound,
  PlugZap,
  Save,
  ShieldCheck,
  Sparkles,
  Copy,
  Laptop,
  Loader2,
  Cpu,
  FolderOpen,
} from 'lucide-react'
import { api } from '../api'

export default function SettingsTab({ health, agyStatus: propAgyStatus, onSettingsChanged }) {
  const [settings, setSettings] = useState(null)
  const [workflowModes, setWorkflowModes] = useState([])
  const [agyModels, setAgyModels] = useState([])
  const [agyStatus, setAgyStatus] = useState(propAgyStatus || null)
  const [serverUrls, setServerUrls] = useState(null)
  const [settingsPath, setSettingsPath] = useState('')
  const [saving, setSaving] = useState(false)
  const [msg, setMsg] = useState('')
  const [testResults, setTestResults] = useState({})
  const [testingTarget, setTestingTarget] = useState('')

  async function load() {
    const [res, agy] = await Promise.all([
      api('/api/settings'),
      api('/api/agy/status').catch(() => null),
    ])
    setSettings(res.settings)
    setWorkflowModes(res.workflow_modes || [])
    setAgyModels(res.agy_recommended_models || agy?.recommended_models || [])
    if (agy) setAgyStatus(agy)
    setServerUrls(res.server_urls)
    setSettingsPath(res.settings_path || '')
  }

  useEffect(() => {
    load().catch((e) => setMsg(`加载设置失败: ${e.message}`))
  }, [])

  function updateSection(section, patch) {
    setSettings((prev) => ({
      ...prev,
      [section]: { ...(prev?.[section] || {}), ...patch },
    }))
  }

  async function saveAll() {
    if (!settings) return
    setSaving(true)
    setMsg('')
    try {
      const res = await api('/api/settings', {
        method: 'PUT',
        body: JSON.stringify(settings),
      })
      setSettings(res.settings)
      setServerUrls(res.server_urls)
      setMsg('配置已按 0600 权限保存至本机。若修改了局域网端口设置，重启工作台后生效。')
      onSettingsChanged?.(res)
    } catch (e) {
      setMsg(`保存失败: ${e.message}`)
    } finally {
      setSaving(false)
    }
  }

  async function testConnection(target) {
    setTestingTarget(target)
    setMsg('')
    try {
      const res = await api('/api/settings/test-connection', {
        method: 'POST',
        body: JSON.stringify({ target }),
      })
      setTestResults((prev) => ({ ...prev, [target]: res }))
      if (res.agy_status) setAgyStatus(res.agy_status)
    } catch (e) {
      setTestResults((prev) => ({ ...prev, [target]: { ok: false, message: e.message } }))
    } finally {
      setTestingTarget('')
    }
  }

  function copyText(text) {
    navigator.clipboard?.writeText(text).then(() => setMsg(`已复制：${text}`)).catch(() => {})
  }

  if (!settings) {
    return <div className="p-8 text-center text-xs text-slate-500">正在加载系统配置...</div>
  }

  const isAgyProvider = settings.llm?.provider === 'antigravity_cli'

  return (
    <div className="space-y-4">
      <div className="studio-panel flex flex-wrap items-center justify-between gap-3 rounded-2xl p-4">
        <div>
          <h2 className="text-sm font-semibold text-slate-900">Antigravity 额度执行引擎、API 通道与桌面工作区设置</h2>
          <p className="mt-0.5 font-mono text-[11px] text-slate-500">
            本地配置：{settingsPath}（0600 权限，密钥自动脱敏）
          </p>
        </div>
        <button
          type="button"
          disabled={saving}
          onClick={saveAll}
          className="btn-sapphire flex items-center gap-1.5 rounded-xl px-4 py-2 text-xs font-medium"
        >
          <Save className="h-3.5 w-3.5" /> {saving ? '保存中...' : '保存全部设置'}
        </button>
      </div>

      {msg && (
        <div className="rounded-xl border border-blue-200 bg-blue-50 px-4 py-2.5 text-xs text-blue-800">
          {msg}
        </div>
      )}

      {/* Section 1: Antigravity CLI & LLM */}
      <div className="studio-panel rounded-2xl p-5 space-y-4 text-xs">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <div className="flex items-center gap-2">
              <span className="rounded-md bg-blue-50 px-2 py-0.5 font-mono text-[10px] font-semibold text-blue-700">
                实时流式输出已开启
              </span>
              <h3 className="flex items-center gap-1.5 text-sm font-semibold text-slate-900">
                <Cpu className="h-4 w-4 text-blue-600" /> 1. 导演写稿、剧本分析与 A05 审查引擎
              </h3>
            </div>
            <p className="mt-0.5 text-slate-500">
              默认通过本机 <span className="font-mono text-blue-700">agy --output-format stream-json</span> 驱动 Antigravity 额度逐字流式输出；也可一键切换 Gemini 或 OpenAI 兼容 API。
            </p>
          </div>
          <button
            type="button"
            disabled={testingTarget === 'llm'}
            onClick={() => testConnection('llm')}
            className="btn-ceramic flex items-center gap-1.5 rounded-xl px-3 py-1.5 text-xs font-medium"
          >
            {testingTarget === 'llm' ? <Loader2 className="h-3.5 w-3.5 animate-spin text-blue-600" /> : <PlugZap className="h-3.5 w-3.5 text-blue-600" />}
            刷新额度 / 测试连接
          </button>
        </div>

        {agyStatus?.quota?.length > 0 && (
          <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
            {agyStatus.quota.map((q, idx) => (
              <div key={idx} className="surface-recessed rounded-xl px-3 py-2.5">
                <div className="text-[10px] text-slate-500">{q.group}</div>
                <div className="mt-0.5 flex items-baseline justify-between">
                  <span className="text-[11px] text-slate-700">{q.window}</span>
                  <span className="font-mono text-sm font-bold text-blue-700">{q.remaining}</span>
                </div>
              </div>
            ))}
          </div>
        )}

        <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
          <div>
            <label className="font-medium text-slate-600">执行引擎提供商</label>
            <select
              value={settings.llm?.provider || 'antigravity_cli'}
              onChange={(e) => {
                const next = e.target.value
                const patch = { provider: next }
                if (next === 'antigravity_cli') {
                  patch.director_model = 'gemini-4-neon-medium'
                  patch.qa_model = 'gemini-4-hydrogen-medium'
                } else if (next === 'gemini' && (settings.llm?.director_model || '').startsWith('gemini-4')) {
                  patch.director_model = 'gemini-2.5-pro'
                  patch.qa_model = 'gemini-2.5-pro'
                }
                updateSection('llm', patch)
              }}
              className="input-ceramic mt-1 w-full rounded-lg px-3 py-2"
            >
              <option value="antigravity_cli">Antigravity 额度流式直驱 (agy，推荐)</option>
              <option value="gemini">Google Gemini 官方 API（独立 Key）</option>
              <option value="openai_compatible">OpenAI 兼容接口（DeepSeek / OpenRouter）</option>
            </select>
          </div>

          <div>
            <label className="font-medium text-slate-600">导演写稿与分析模型</label>
            {isAgyProvider ? (
              <select
                value={settings.llm?.director_model || 'gemini-4-neon-medium'}
                onChange={(e) => updateSection('llm', { director_model: e.target.value })}
                className="input-ceramic mt-1 w-full rounded-lg px-3 py-2 font-mono text-blue-700"
              >
                {agyModels.map((m) => (
                  <option key={m.id} value={m.id}>{m.label || m.id}</option>
                ))}
              </select>
            ) : (
              <input
                value={settings.llm?.director_model || ''}
                onChange={(e) => updateSection('llm', { director_model: e.target.value })}
                className="input-ceramic mt-1 w-full rounded-lg px-3 py-2 font-mono"
              />
            )}
          </div>

          <div>
            <label className="font-medium text-slate-600">A05 独立快审模型</label>
            {isAgyProvider ? (
              <select
                value={settings.llm?.qa_model || 'gemini-4-hydrogen-medium'}
                onChange={(e) => updateSection('llm', { qa_model: e.target.value })}
                className="input-ceramic mt-1 w-full rounded-lg px-3 py-2 font-mono text-emerald-700"
              >
                {agyModels.map((m) => (
                  <option key={m.id} value={m.id}>{m.label || m.id}</option>
                ))}
              </select>
            ) : (
              <input
                value={settings.llm?.qa_model || ''}
                onChange={(e) => updateSection('llm', { qa_model: e.target.value })}
                className="input-ceramic mt-1 w-full rounded-lg px-3 py-2 font-mono"
              />
            )}
          </div>

          <div>
            <label className="font-medium text-slate-600">默认并发数 (1–8)</label>
            <input
              type="number"
              min="1"
              max="8"
              value={settings.llm?.max_concurrency ?? 3}
              onChange={(e) => updateSection('llm', { max_concurrency: Number(e.target.value) })}
              className="input-ceramic mt-1 w-full rounded-lg px-3 py-2 font-mono"
            />
          </div>

          {!isAgyProvider && (
            <div>
              <label className="font-medium text-slate-600">
                API Key {settings.llm?.api_key_configured && <span className="text-emerald-600">（已配置）</span>}
              </label>
              <input
                type="password"
                placeholder="留空读取环境变量"
                value={settings.llm?.api_key || ''}
                onChange={(e) => updateSection('llm', { api_key: e.target.value })}
                className="input-ceramic mt-1 w-full rounded-lg px-3 py-2 font-mono"
              />
            </div>
          )}

          {settings.llm?.provider === 'openai_compatible' && (
            <div>
              <label className="font-medium text-slate-600">OpenAI 兼容 Base URL</label>
              <input
                placeholder="https://api.openai.com/v1"
                value={settings.llm?.base_url || ''}
                onChange={(e) => updateSection('llm', { base_url: e.target.value })}
                className="input-ceramic mt-1 w-full rounded-lg px-3 py-2 font-mono"
              />
            </div>
          )}
        </div>

        {testResults.llm && (
          <div className={`rounded-xl border p-2.5 ${testResults.llm.ok ? 'border-emerald-200 bg-emerald-50 text-emerald-800' : 'border-rose-200 bg-rose-50 text-rose-800'}`}>
            {testResults.llm.message}
          </div>
        )}
      </div>

      {/* Section 2: Image Channel & Xiaoice */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="studio-panel rounded-2xl p-5 space-y-3 text-xs">
          <div className="flex items-center justify-between">
            <h3 className="flex items-center gap-1.5 text-sm font-semibold text-slate-900">
              <KeyRound className="h-4 w-4 text-blue-600" /> 2. 闸门 1 图像生成通道（Gemini 3 / 小冰回抓）
            </h3>
            <button
              type="button"
              disabled={testingTarget === 'image'}
              onClick={() => testConnection('image')}
              className="btn-ceramic rounded-lg px-2.5 py-1 text-[11px]"
            >
              {testingTarget === 'image' ? '检测中...' : '检测图像通道'}
            </button>
          </div>
          <div className="grid grid-cols-2 gap-2">
            <select
              value={settings.image?.provider || 'xiaoice_chrome'}
              onChange={(e) => updateSection('image', { provider: e.target.value })}
              className="input-ceramic rounded-lg px-2.5 py-2"
            >
              <option value="xiaoice_chrome">小冰专属 Chrome 文生图+回抓</option>
              <option value="gemini_3">Gemini 3 本地直出（需 Key）</option>
            </select>
            <input
              value={settings.image?.model || ''}
              onChange={(e) => updateSection('image', { model: e.target.value })}
              className="input-ceramic rounded-lg px-2.5 py-2 font-mono"
            />
          </div>
          <input
            type="password"
            placeholder="可选：填入 GEMINI_API_KEY 以启用本地直出生图"
            value={settings.image?.api_key || ''}
            onChange={(e) => updateSection('image', { api_key: e.target.value })}
            className="input-ceramic w-full rounded-lg px-3 py-2 font-mono"
          />
          {testResults.image && (
            <div className={`rounded-lg border p-2 ${testResults.image.ok ? 'border-emerald-200 bg-emerald-50 text-emerald-800' : 'border-amber-200 bg-amber-50 text-amber-900'}`}>
              {testResults.image.message}
            </div>
          )}
        </div>

        <div className="studio-panel rounded-2xl p-5 space-y-3 text-xs">
          <div className="flex items-center justify-between">
            <h3 className="flex items-center gap-1.5 text-sm font-semibold text-slate-900">
              <FolderOpen className="h-4 w-4 text-blue-600" /> 3. 桌面工作区与局域网共享
            </h3>
            <span className="font-mono text-[11px] text-slate-500">
              9222 Chrome: {health?.chrome_cdp?.connected ? '在线' : '按需启动'}
            </span>
          </div>
          <input
            value={settings.workspace?.desktop_helper_root || ''}
            onChange={(e) => updateSection('workspace', { desktop_helper_root: e.target.value })}
            className="input-ceramic w-full rounded-lg px-3 py-2 font-mono text-blue-700"
          />
          <div className="grid grid-cols-2 gap-2">
            <label className="surface-recessed flex items-center gap-2 rounded-lg px-3 py-2">
              <input
                type="checkbox"
                checked={Boolean(settings.server?.lan_enabled)}
                onChange={(e) => updateSection('server', { lan_enabled: e.target.checked })}
              />
              开启局域网访问
            </label>
            <div className="surface-recessed flex items-center justify-between rounded-lg px-3 py-2">
              <span className="truncate font-mono text-blue-700">{serverUrls?.lan_url || 'http://127.0.0.1:8765'}</span>
              <button type="button" onClick={() => copyText(serverUrls?.lan_url || 'http://127.0.0.1:8765')} className="text-slate-500 hover:text-blue-700">
                <Copy className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
        </div>
      </div>

      {/* Section 3: Workflow Mode Cards */}
      <div className="studio-panel rounded-2xl p-5 space-y-3">
        <h3 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
          <Sparkles className="h-4 w-4 text-blue-600" /> 4. 导航工作流视图模式（实时联动顶部阶段栏）
        </h3>
        <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
          {workflowModes.map((m) => {
            const active = settings.workflow_mode === m.id
            return (
              <button
                key={m.id}
                type="button"
                onClick={() => setSettings({ ...settings, workflow_mode: m.id })}
                className={`rounded-xl border p-4 text-left transition ${
                  active ? 'border-blue-600 bg-blue-50/60 shadow-sm' : 'border-slate-200 bg-white hover:border-blue-300'
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-semibold text-slate-900">{m.title}</span>
                  {active && <CheckCircle2 className="h-4 w-4 shrink-0 text-blue-600" />}
                </div>
                <p className="mt-1.5 text-[11px] leading-relaxed text-slate-500">{m.description}</p>
              </button>
            )
          })}
        </div>
      </div>
    </div>
  )
}
