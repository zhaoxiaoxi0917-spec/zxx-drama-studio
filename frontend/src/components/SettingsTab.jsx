import React, { useEffect, useState } from 'react'
import {
  CheckCircle2,
  Globe,
  KeyRound,
  PlugZap,
  Save,
  Sparkles,
  Copy,
  Loader2,
  Cpu,
  FolderOpen,
  Blocks,
  Download,
  RefreshCw,
} from 'lucide-react'
import { api, triggerBrowserDownload } from '../api'

export default function SettingsTab({ health, agyStatus: propAgyStatus, onSettingsChanged }) {
  const [settings, setSettings] = useState(null)
  const [workflowModes, setWorkflowModes] = useState([])
  const [agyModels, setAgyModels] = useState([])
  const [agyStatus, setAgyStatus] = useState(propAgyStatus || null)
  const [serverUrls, setServerUrls] = useState(null)
  const [lanStatus, setLanStatus] = useState(null)
  const [pluginStatus, setPluginStatus] = useState(null)
  const [settingsPath, setSettingsPath] = useState('')
  const [saving, setSaving] = useState(false)
  const [installingPlugin, setInstallingPlugin] = useState(false)
  const [msg, setMsg] = useState('')
  const [testResults, setTestResults] = useState({})
  const [testingTarget, setTestingTarget] = useState('')

  async function load() {
    const [res, agy, lan, plg] = await Promise.all([
      api('/api/settings'),
      api('/api/agy/status').catch(() => null),
      api('/api/lan/status').catch(() => null),
      api('/api/antigravity/plugin-status').catch(() => null),
    ])
    setSettings(res.settings)
    setWorkflowModes(res.workflow_modes || [])
    setAgyModels(res.agy_recommended_models || agy?.recommended_models || agy?.models || [])
    if (agy) setAgyStatus(agy)
    setServerUrls(res.server_urls)
    setLanStatus(lan)
    setPluginStatus(plg)
    setSettingsPath(res.settings_path || '')
  }

  useEffect(() => {
    load().catch((e) => setMsg(`加载系统配置失败: ${e.message}`))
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
      const lan = await api('/api/lan/status').catch(() => null)
      if (lan) setLanStatus(lan)
      setMsg('配置已按 0600 权限保存至本机，zxxdrama 局域网广播已同步刷新。')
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

  async function probeGemini4() {
    setTestingTarget('probe')
    setMsg('')
    try {
      const provider = settings?.llm?.provider || 'google_account_gemini4'
      const model = settings?.llm?.director_model || 'gemini-4-neon-medium'
      const res = await api('/api/llm/diagnose', {
        method: 'POST',
        body: JSON.stringify({
          provider,
          model,
          base_url: settings?.llm?.base_url || '',
          api_key: settings?.llm?.api_key || '',
          run_live_probe: true,
        }),
      }).catch(() =>
        api('/api/agy/probe', {
          method: 'POST',
          body: JSON.stringify({ model }),
        })
      )
      setTestResults((prev) => ({
        ...prev,
        llm: {
          ok: Boolean(res.ok),
          message:
            res.message ||
            `${res.resolved_model || model} 实测成功${res.latency_ms ? ` (${res.latency_ms}ms)` : ''}`,
        },
      }))
    } catch (e) {
      setTestResults((prev) => ({
        ...prev,
        llm: { ok: false, message: `推理诊断失败: ${e.message}` },
      }))
    } finally {
      setTestingTarget('')
    }
  }

  async function installAntigravityPlugin() {
    setInstallingPlugin(true)
    setMsg('')
    try {
      const res = await api('/api/antigravity/install-plugin', { method: 'POST' })
      setMsg(res.message || '已同步安装至 ~/.gemini/config/plugins/zxx-drama-studio')
      const plg = await api('/api/antigravity/plugin-status').catch(() => null)
      if (plg) setPluginStatus(plg)
      onSettingsChanged?.()
    } catch (e) {
      setMsg(`插件同步失败: ${e.message}`)
    } finally {
      setInstallingPlugin(false)
    }
  }

  async function restartLanBroadcast() {
    try {
      const lan = await api('/api/lan/restart', { method: 'POST' })
      setLanStatus(lan)
      setMsg(`zxxdrama 局域网 Bonjour/mDNS 广播已刷新：${lan.mdns_url || 'http://zxxdrama.local:8765'}`)
    } catch (e) {
      setMsg(`刷新广播失败: ${e.message}`)
    }
  }

  function copyText(text) {
    navigator.clipboard
      ?.writeText(text)
      .then(() => setMsg(`已复制：${text}`))
      .catch(() => {})
  }

  if (!settings) {
    return <div className="p-8 text-center text-xs text-slate-500">正在加载系统与局域网配置...</div>
  }

  const curProvider = settings.llm?.provider || 'google_account_gemini4'
  const isGoogleLocal = curProvider === 'google_account_gemini4' || curProvider === 'antigravity_cli'
  const lanHost = settings.server?.lan_hostname || 'zxxdrama'
  const hostsOneLiner =
    lanStatus?.hosts_cmd || `sudo sh -c 'grep -q "${lanHost}" /etc/hosts || echo "127.0.0.1 ${lanHost}" >> /etc/hosts'`

  return (
    <div className="space-y-4">
      <div className="studio-panel flex flex-wrap items-center justify-between gap-3 rounded-2xl p-4">
        <div>
          <h2 className="text-sm font-bold text-slate-900">
            Antigravity IDE 双向互通、专属局域网（zxxdrama）与多模型推理配置
          </h2>
          <p className="mt-0.5 font-mono text-[11px] text-slate-500">
            本机安全配置：{settingsPath}（0600 权限存储）
          </p>
        </div>
        <button
          type="button"
          disabled={saving}
          onClick={saveAll}
          className="btn-sapphire flex items-center gap-1.5 rounded-xl px-4 py-2 text-xs font-semibold"
        >
          <Save className="h-3.5 w-3.5" /> {saving ? '正在保存...' : '保存全部设置'}
        </button>
      </div>

      {msg && (
        <div className="rounded-xl border border-blue-200 bg-blue-50 px-4 py-2.5 text-xs font-medium text-blue-900">
          {msg}
        </div>
      )}

      {/* Section 0: zxxdrama LAN + Antigravity IDE Marketplace Plugin */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {/* zxxdrama Dedicated LAN Card */}
        <div className="studio-panel rounded-2xl p-5 space-y-3 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="flex items-center gap-1.5 text-sm font-bold text-slate-900">
              <Globe className="h-4 w-4 text-blue-600" /> 专属局域网中心（{lanHost}）
            </h3>
            <div className="flex items-center gap-1.5">
              {lanStatus?.hosts_configured !== undefined && (
                <span
                  className={`rounded-full px-2 py-0.5 font-mono text-[10px] font-bold ${
                    lanStatus.hosts_configured ? 'bg-emerald-50 text-emerald-700' : 'bg-slate-100 text-slate-600'
                  }`}
                >
                  {lanStatus.hosts_configured ? '/etc/hosts 已映射' : '支持 hosts 简写'}
                </span>
              )}
              <span
                className={`rounded-full px-2.5 py-0.5 font-mono text-[10px] font-bold ${
                  lanStatus?.bonjour_active ? 'bg-emerald-50 text-emerald-700' : 'bg-blue-50 text-blue-700'
                }`}
              >
                {lanStatus?.bonjour_active ? 'Bonjour 广播在线' : '0.0.0.0 共享就绪'}
              </span>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="text-[11px] font-medium text-slate-600">专属局域网标识名</label>
              <input
                value={lanHost}
                onChange={(e) => updateSection('server', { lan_hostname: e.target.value })}
                className="input-ceramic mt-1 w-full rounded-lg px-2.5 py-1.5 font-mono font-bold text-blue-700"
              />
            </div>
            <div>
              <label className="text-[11px] font-medium text-slate-600">局域网访问 PIN（可选）</label>
              <input
                type="password"
                placeholder="留空免密访问"
                value={settings.server?.access_pin || ''}
                onChange={(e) => updateSection('server', { access_pin: e.target.value })}
                className="input-ceramic mt-1 w-full rounded-lg px-2.5 py-1.5 font-mono"
              />
            </div>
          </div>

          <div className="space-y-1.5">
            {[
              {
                label: 'mDNS 零配置局域网地址',
                val: lanStatus?.mdns_url || serverUrls?.lan_mdns_url || `http://${lanHost}.local:8765`,
              },
              {
                label: '短域名直连地址 (Backend)',
                val: lanStatus?.short_url || `http://${lanHost}:8765`,
              },
              {
                label: 'Vite 前端热更新局域网地址',
                val: serverUrls?.vite_lan_url || `http://${lanHost}.local:5173`,
              },
              {
                label: '局域网 IP 直连地址',
                val: lanStatus?.lan_url || serverUrls?.lan_url || 'http://127.0.0.1:8765',
              },
            ].map((row) => (
              <div
                key={row.label}
                className="surface-recessed flex items-center justify-between gap-2 rounded-lg px-3 py-1.5"
              >
                <span className="text-[11px] text-slate-500">{row.label}</span>
                <div className="flex items-center gap-2">
                  <span className="font-mono text-[11px] font-semibold text-blue-700">{row.val}</span>
                  <button
                    type="button"
                    onClick={() => copyText(row.val)}
                    className="text-slate-500 hover:text-blue-700"
                    title="复制链接"
                  >
                    <Copy className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
            ))}
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
            <label className="flex items-center gap-2 text-xs font-medium text-slate-700">
              <input
                type="checkbox"
                checked={Boolean(settings.server?.lan_enabled)}
                onChange={(e) => updateSection('server', { lan_enabled: e.target.checked })}
              />
              开启 0.0.0.0 局域网访问与 macOS Bonjour 广播
            </label>
            <button
              type="button"
              onClick={restartLanBroadcast}
              className="btn-ceramic flex items-center gap-1 rounded-lg px-2.5 py-1 text-[11px] font-semibold"
            >
              <RefreshCw className="h-3 w-3" /> 刷新广播
            </button>
          </div>

          <div className="rounded-lg border border-slate-200/80 bg-slate-50/90 p-2.5 font-mono text-[10px] text-slate-600 space-y-1">
            <div className="flex items-center justify-between font-sans text-[11px]">
              <span>一键配置本机短域名 <code className="font-mono text-blue-700">http://{lanHost}:8765</code> 解析命令：</span>
              <button
                type="button"
                onClick={() => copyText(hostsOneLiner)}
                className="font-semibold text-blue-600 hover:underline"
              >
                复制命令
              </button>
            </div>
            <div className="truncate text-slate-800">{hostsOneLiner}</div>
          </div>
        </div>

        {/* Antigravity IDE Interop & Marketplace Plugin Card */}
        <div className="studio-panel rounded-2xl p-5 space-y-3 text-xs">
          <div className="flex items-center justify-between">
            <h3 className="flex items-center gap-1.5 text-sm font-bold text-slate-900">
              <Blocks className="h-4 w-4 text-blue-600" /> Antigravity IDE 互通 &amp; 插件市场扩展包
            </h3>
            <span
              className={`rounded-full px-2.5 py-0.5 font-mono text-[10px] font-bold ${
                pluginStatus?.installed ? 'bg-emerald-50 text-emerald-700' : 'bg-amber-50 text-amber-800'
              }`}
            >
              {pluginStatus?.installed
                ? `已同步安装 v${pluginStatus.installed_version || '3.0.0'}`
                : '待同步至 Antigravity'}
            </span>
          </div>

          <p className="text-[11px] leading-relaxed text-slate-600">
            通过内置标准 MCP Server（<code className="font-mono">backend.mcp_server</code>）与符合规范的{' '}
            <code className="font-mono">plugin.json</code>，实现 Antigravity IDE 与 <code className="font-mono">zxxdrama</code> 双向互通，并可一键导出标准插件市场 <code className="font-mono">.zip</code> 扩展包。
          </p>

          {pluginStatus?.target_dir && (
            <div className="rounded-lg bg-slate-50 px-2.5 py-1.5 font-mono text-[10px] text-slate-600 truncate">
              插件目录：{pluginStatus.target_dir}
            </div>
          )}

          <div className="surface-recessed rounded-xl p-2.5">
            <div className="mb-1.5 text-[10px] font-semibold text-slate-500">
              已互通暴露的 Antigravity MCP 工具（{pluginStatus?.mcp_tools?.length || 0} 个）：
            </div>
            <div className="flex max-h-28 flex-wrap gap-1 overflow-y-auto">
              {(pluginStatus?.mcp_tools || []).map((t) => {
                const name = typeof t === 'string' ? t : t.name
                return (
                  <span
                    key={name}
                    className="rounded bg-white px-2 py-0.5 font-mono text-[10px] text-blue-800 shadow-2xs"
                  >
                    {name}
                  </span>
                )
              })}
            </div>
          </div>

          <div className="flex flex-wrap gap-2 pt-1">
            <button
              type="button"
              disabled={installingPlugin}
              onClick={installAntigravityPlugin}
              className="btn-sapphire flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-semibold"
            >
              {installingPlugin ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Blocks className="h-3.5 w-3.5" />
              )}
              一键同步/安装到 Antigravity IDE
            </button>
            <button
              type="button"
              onClick={() => triggerBrowserDownload('/api/antigravity/export-plugin-zip')}
              className="btn-ceramic flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-semibold text-blue-700"
            >
              <Download className="h-3.5 w-3.5" /> 导出插件市场包 (.zip)
            </button>
          </div>
        </div>
      </div>

      {/* Section 1: Gemini 4 / Simulated Reasoning / External LLM */}
      <div className="studio-panel rounded-2xl p-5 space-y-4 text-xs">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <div className="flex items-center gap-2">
              <span className="rounded-md bg-blue-50 px-2 py-0.5 font-mono text-[10px] font-semibold text-blue-700">
                Google 账号直连 + 模拟推理双保险
              </span>
              <h3 className="flex items-center gap-1.5 text-sm font-semibold text-slate-900">
                <Cpu className="h-4 w-4 text-blue-600" /> 1. 全局默认推理模型与复查引擎
              </h3>
            </div>
            <p className="mt-0.5 text-slate-500">
              支持本机 Google 账号多路由调用 Gemini 4、离线高拟真模拟推理，或接入任意 OpenAI / DeepSeek / Claude API。
            </p>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={testingTarget === 'probe'}
              onClick={probeGemini4}
              className="btn-sapphire flex items-center gap-1.5 rounded-xl px-3 py-1.5 text-xs font-semibold"
            >
              {testingTarget === 'probe' ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Sparkles className="h-3.5 w-3.5" />
              )}
              诊断并实测推理连通
            </button>
            <button
              type="button"
              disabled={testingTarget === 'llm'}
              onClick={() => testConnection('llm')}
              className="btn-ceramic flex items-center gap-1.5 rounded-xl px-3 py-1.5 text-xs font-medium"
            >
              {testingTarget === 'llm' ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin text-blue-600" />
              ) : (
                <PlugZap className="h-3.5 w-3.5 text-blue-600" />
              )}
              刷新额度状态
            </button>
          </div>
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
            <label className="font-medium text-slate-600">默认执行引擎提供商</label>
            <select
              value={curProvider}
              onChange={(e) => {
                const next = e.target.value
                const patch = { provider: next }
                if (next === 'google_account_gemini4' || next === 'antigravity_cli') {
                  patch.director_model = 'gemini-4-neon-medium'
                  patch.qa_model = 'gemini-4-hydrogen-medium'
                } else if (next === 'simulated_reasoning') {
                  patch.director_model = 'zx-director-sim-v4'
                  patch.qa_model = 'zx-director-sim-v4'
                } else if (next === 'gemini') {
                  patch.director_model = 'gemini-2.5-pro'
                  patch.qa_model = 'gemini-2.5-flash'
                }
                updateSection('llm', patch)
              }}
              className="input-ceramic mt-1 w-full rounded-lg px-3 py-2"
            >
              <option value="google_account_gemini4">本机 Google 账号 Gemini 4 直连（推荐）</option>
              <option value="simulated_reasoning">模拟推理（Simulated Director Reasoning）</option>
              <option value="gemini">Google Gemini 官方 API Key</option>
              <option value="openai_compatible">OpenAI 兼容接口（DeepSeek / OpenRouter）</option>
              <option value="claude">Anthropic Claude API</option>
            </select>
          </div>

          <div>
            <label className="font-medium text-slate-600">默认导演写稿模型</label>
            {isGoogleLocal && agyModels.length > 0 ? (
              <select
                value={settings.llm?.director_model || 'gemini-4-neon-medium'}
                onChange={(e) => updateSection('llm', { director_model: e.target.value })}
                className="input-ceramic mt-1 w-full rounded-lg px-3 py-2 font-mono text-blue-700"
              >
                {agyModels.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.label || m.id}
                  </option>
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
            <label className="font-medium text-slate-600">默认 A05 独立复查模型</label>
            {isGoogleLocal && agyModels.length > 0 ? (
              <select
                value={settings.llm?.qa_model || 'gemini-4-hydrogen-medium'}
                onChange={(e) => updateSection('llm', { qa_model: e.target.value })}
                className="input-ceramic mt-1 w-full rounded-lg px-3 py-2 font-mono text-emerald-700"
              >
                {agyModels.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.label || m.id}
                  </option>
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

          {!isGoogleLocal && curProvider !== 'simulated_reasoning' && (
            <>
              <div>
                <label className="font-medium text-slate-600">
                  API Key {settings.llm?.api_key_configured && <span className="text-emerald-600">（已配置）</span>}
                </label>
                <input
                  type="password"
                  placeholder="sk-... 或 AIza..."
                  value={settings.llm?.api_key || ''}
                  onChange={(e) => updateSection('llm', { api_key: e.target.value })}
                  className="input-ceramic mt-1 w-full rounded-lg px-3 py-2 font-mono"
                />
              </div>
              <div className="md:col-span-2">
                <label className="font-medium text-slate-600">自定义 API Base URL（可选）</label>
                <input
                  placeholder="https://api.openai.com/v1"
                  value={settings.llm?.base_url || ''}
                  onChange={(e) => updateSection('llm', { base_url: e.target.value })}
                  className="input-ceramic mt-1 w-full rounded-lg px-3 py-2 font-mono"
                />
              </div>
            </>
          )}
        </div>

        {testResults.llm && (
          <div
            className={`rounded-xl border p-2.5 ${
              testResults.llm.ok
                ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
                : 'border-rose-200 bg-rose-50 text-rose-800'
            }`}
          >
            {testResults.llm.message}
          </div>
        )}
      </div>

      {/* Section 2: Image Channel & Desktop Helper */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="studio-panel rounded-2xl p-5 space-y-3 text-xs">
          <div className="flex items-center justify-between">
            <h3 className="flex items-center gap-1.5 text-sm font-semibold text-slate-900">
              <KeyRound className="h-4 w-4 text-blue-600" /> 2. 闸门 1 图像生成通道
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
              <option value="xiaoice_chrome">小冰托管 Chrome 文生图+回抓</option>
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
            <div
              className={`rounded-lg border p-2 ${
                testResults.image.ok
                  ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
                  : 'border-amber-200 bg-amber-50 text-amber-900'
              }`}
            >
              {testResults.image.message}
            </div>
          )}
        </div>

        <div className="studio-panel rounded-2xl p-5 space-y-3 text-xs">
          <div className="flex items-center justify-between">
            <h3 className="flex items-center gap-1.5 text-sm font-semibold text-slate-900">
              <FolderOpen className="h-4 w-4 text-blue-600" /> 3. 短剧项目本地归档路径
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
          <p className="text-[11px] text-slate-500">
            所有通过网页新建的短剧项目、上传资产图、提示词与复查报告均自动归档至标准制片目录结构中。
          </p>
        </div>
      </div>

      {/* Section 3: Workflow Mode Cards */}
      {workflowModes.length > 0 && (
        <div className="studio-panel rounded-2xl p-5 space-y-3">
          <h3 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
            <Sparkles className="h-4 w-4 text-blue-600" /> 4. 顶部导航精简模式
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
                    active
                      ? 'border-blue-600 bg-blue-50/60 shadow-sm'
                      : 'border-slate-200 bg-white hover:border-blue-300'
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
      )}
    </div>
  )
}
