import React, { useEffect, useState } from 'react'
import {
  Globe,
  Chrome,
  PlugZap,
  Plus,
  Trash2,
  Send,
  Wand2,
  Play,
  CheckCircle2,
  AlertTriangle,
  Loader2,
  Puzzle,
  Sparkles,
  Rocket,
  Eye,
  Code2,
} from 'lucide-react'
import { api } from '../api'
import Gate2XiaoiceTab from './Gate2XiaoiceTab'

export default function AutomationHubTab({
  projectId,
  project,
  segments,
  incomingPrompt = '',
  onRefresh,
}) {
  const [subTab, setSubTab] = useState('platforms') // platforms | skills | xiaoice
  const [platforms, setPlatforms] = useState([])
  const [extBridge, setExtBridge] = useState(null)
  const [recipes, setRecipes] = useState([])

  const [promptBox, setPromptBox] = useState(incomingPrompt || '')
  const [busyKey, setBusyKey] = useState('')
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')
  const [inspectResults, setInspectResults] = useState({})
  const [apiCallResult, setApiCallResult] = useState(null)

  // Add / Edit Custom Platform Modal state
  const [showAddPlatform, setShowAddPlatform] = useState(false)
  const [platForm, setPlatForm] = useState({
    name: '',
    category: 'custom_api',
    connection_mode: 'hybrid',
    web_url: '',
    api_endpoint: '',
    http_method: 'POST',
    auth_type: 'bearer',
    api_key: '',
    default_model: '',
    body_template: '{"prompt": "{{prompt}}", "model": "{{model}}"}',
    notes: '',
  })

  // Skill Automation Builder state
  const [builderPlatId, setBuilderPlatId] = useState('higgsfield')
  const [builderName, setBuilderName] = useState('')
  const [builderGoal, setBuilderGoal] = useState('')
  const [builderPreferApi, setBuilderPreferApi] = useState(false)
  const [runResults, setRunResults] = useState({})

  useEffect(() => {
    if (incomingPrompt) setPromptBox(incomingPrompt)
  }, [incomingPrompt])

  async function loadAll() {
    const [pRes, rRes] = await Promise.all([
      api('/api/platforms').catch(() => ({ platforms: [], extension_bridge: null })),
      api('/api/automation/recipes').catch(() => ({ recipes: [] })),
    ])
    setPlatforms(pRes.platforms || [])
    setExtBridge(pRes.extension_bridge || null)
    setRecipes(rRes.recipes || [])
  }

  useEffect(() => {
    loadAll()
  }, [])

  async function openManagedSite(platId) {
    setBusyKey(`open:${platId}`)
    setErr('')
    setMsg('')
    try {
      const res = await api(`/api/platforms/${platId}/open-browser`, { method: 'POST' })
      setMsg(res.message)
    } catch (e) {
      setErr(`托管打开失败：${e.message}`)
    } finally {
      setBusyKey('')
    }
  }

  async function inspectSite(platId) {
    setBusyKey(`inspect:${platId}`)
    setErr('')
    try {
      const res = await api(`/api/platforms/${platId}/inspect-browser`)
      setInspectResults((prev) => ({ ...prev, [platId]: res }))
      setMsg(res.message)
    } catch (e) {
      setErr(`检测失败：${e.message}`)
    } finally {
      setBusyKey('')
    }
  }

  async function fillBrowserPrompt(platId) {
    if (!promptBox.trim()) {
      setErr('请先在上方提示词框输入或从「极速创作台」带入提示词内容')
      return
    }
    setBusyKey(`fill:${platId}`)
    setErr('')
    setMsg('')
    try {
      const res = await api(`/api/platforms/${platId}/fill-browser`, {
        method: 'POST',
        body: JSON.stringify({ prompt: promptBox }),
      })
      setMsg(res.message)
    } catch (e) {
      setErr(`注入草稿失败：${e.message}`)
    } finally {
      setBusyKey('')
    }
  }

  async function callPlatformApi(platId) {
    setBusyKey(`api:${platId}`)
    setErr('')
    setMsg('')
    setApiCallResult(null)
    try {
      const res = await api(`/api/platforms/${platId}/invoke-api`, {
        method: 'POST',
        body: JSON.stringify({ prompt: promptBox, variables: {} }),
      })
      setApiCallResult(res)
      setMsg(`API 调用完成：${res.platform_name} 返回 HTTP ${res.status_code}`)
    } catch (e) {
      setErr(`API 调用失败：${e.message}`)
    } finally {
      setBusyKey('')
    }
  }

  async function saveNewPlatform(e) {
    e.preventDefault()
    setBusyKey('save_plat')
    setErr('')
    try {
      await api('/api/platforms', {
        method: 'POST',
        body: JSON.stringify(platForm),
      })
      setShowAddPlatform(false)
      setPlatForm({
        name: '',
        category: 'custom_api',
        connection_mode: 'hybrid',
        web_url: '',
        api_endpoint: '',
        http_method: 'POST',
        auth_type: 'bearer',
        api_key: '',
        default_model: '',
        body_template: '{"prompt": "{{prompt}}", "model": "{{model}}"}',
        notes: '',
      })
      setMsg('已保存新的平台 / API 连接器')
      await loadAll()
    } catch (e2) {
      setErr(`保存连接器失败：${e2.message}`)
    } finally {
      setBusyKey('')
    }
  }

  async function removePlatform(platId) {
    try {
      await api(`/api/platforms/${platId}`, { method: 'DELETE' })
      setMsg('已删除自定义连接器')
      await loadAll()
    } catch (e) {
      setErr(e.message)
    }
  }

  async function buildSkillRecipe(e) {
    e.preventDefault()
    if (!builderGoal.trim()) return
    setBusyKey('build_skill')
    setErr('')
    setMsg('')
    try {
      const res = await api('/api/automation/recipes/build', {
        method: 'POST',
        body: JSON.stringify({
          platform_id: builderPlatId,
          name: builderName,
          skill_goal: builderGoal,
          use_api_if_available: builderPreferApi,
        }),
      })
      setBuilderName('')
      setBuilderGoal('')
      setMsg(
        `已自动编译并保存自动化 Skill「${res.recipe.name}」（共 ${res.recipe.steps.length} 步` +
          (res.ai_compiled ? ' · Gemini 4 编译' : ' · 标准模板编译') +
          '）'
      )
      await loadAll()
    } catch (e2) {
      setErr(`搭建自动化 Skill 失败：${e2.message}`)
    } finally {
      setBusyKey('')
    }
  }

  async function runSkillRecipe(recipeId, dryRun = false) {
    setBusyKey(`run:${recipeId}:${dryRun}`)
    setErr('')
    setMsg('')
    try {
      const res = await api(`/api/automation/recipes/${recipeId}/run`, {
        method: 'POST',
        body: JSON.stringify({
          input_text: promptBox || '一位身穿白色风衣的女子在雨夜东京街头回眸，电影感冷暖光对比，9:16 竖屏',
          dry_run: dryRun,
        }),
      })
      setRunResults((prev) => ({ ...prev, [recipeId]: res }))
      setMsg(`${dryRun ? '演练完成' : '执行完成'}：${res.recipe_name}（${res.steps.length} 个步骤）`)
    } catch (e) {
      setErr(`执行 Skill 失败：${e.message}`)
    } finally {
      setBusyKey('')
    }
  }

  async function removeRecipe(recipeId) {
    try {
      await api(`/api/automation/recipes/${recipeId}`, { method: 'DELETE' })
      await loadAll()
    } catch (e) {
      setErr(e.message)
    }
  }

  return (
    <div className="space-y-4">
      {/* Sub-navigation */}
      <div className="studio-panel flex flex-wrap items-center justify-between gap-2 rounded-2xl p-3">
        <div className="flex flex-wrap gap-1.5">
          {[
            { id: 'platforms', label: '多平台登录态托管 & API 连接器（小冰 / Higgsfield / Liblib）', icon: Globe },
            { id: 'skills', label: 'Skill 自动化搭建与执行引擎', icon: Wand2 },
            { id: 'xiaoice', label: '小冰 V4.6 专业编译与防重台账', icon: Rocket },
          ].map((t) => {
            const Icon = t.icon
            return (
              <button
                key={t.id}
                type="button"
                onClick={() => setSubTab(t.id)}
                className={`flex items-center gap-1.5 rounded-xl px-3 py-1.5 text-xs font-semibold transition ${
                  subTab === t.id ? 'btn-sapphire' : 'btn-ceramic'
                }`}
              >
                <Icon className="h-3.5 w-3.5" /> {t.label}
              </button>
            )
          })}
        </div>
        {subTab === 'platforms' && (
          <button
            type="button"
            onClick={() => setShowAddPlatform((v) => !v)}
            className="btn-sapphire flex items-center gap-1 rounded-xl px-3 py-1.5 text-xs font-semibold"
          >
            <Plus className="h-3.5 w-3.5" /> 新增网站 / 大模型 API
          </button>
        )}
      </div>

      {msg && <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-2 text-xs text-emerald-800">{msg}</div>}
      {err && <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-2 text-xs text-rose-800">{err}</div>}

      {/* Shared Prompt Input Payload Box for Platform Injection / API Call / Skill Execution */}
      {subTab !== 'xiaoice' && (
        <div className="studio-panel rounded-2xl p-4 space-y-2 text-xs">
          <div className="flex items-center justify-between">
            <span className="font-semibold text-slate-900">待投递 / 待执行的提示词与素材内容</span>
            <span className="font-mono text-[11px] text-slate-500">{promptBox.length} 字符</span>
          </div>
          <textarea
            rows={4}
            value={promptBox}
            onChange={(e) => setPromptBox(e.target.value)}
            placeholder="从「01 极速创作台」一键带入，或直接粘贴任意提示词/分镜文本，用于托管填入小冰、Higgsfield、Liblib 或驱动自动化 Skill..."
            className="input-ceramic w-full rounded-xl p-2.5 font-mono text-xs"
          />
        </div>
      )}

      {/* SUB-TAB 1: Multi-Platform Managed Login & API Connectors */}
      {subTab === 'platforms' && (
        <div className="space-y-4">
          {/* Add Platform Form */}
          {showAddPlatform && (
            <form onSubmit={saveNewPlatform} className="studio-panel rounded-2xl p-5 space-y-3 text-xs">
              <div className="text-sm font-bold text-slate-900">新增外部网站 / 大模型 API 连接器</div>
              <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
                <div>
                  <label className="font-medium text-slate-600">平台名称 *</label>
                  <input
                    required
                    value={platForm.name}
                    onChange={(e) => setPlatForm({ ...platForm, name: e.target.value })}
                    placeholder="如：DeepSeek / Kling / Runway / 自建API"
                    className="input-ceramic mt-1 w-full rounded-lg px-2.5 py-2"
                  />
                </div>
                <div>
                  <label className="font-medium text-slate-600">连接模式</label>
                  <select
                    value={platForm.connection_mode}
                    onChange={(e) => setPlatForm({ ...platForm, connection_mode: e.target.value })}
                    className="input-ceramic mt-1 w-full rounded-lg px-2.5 py-2"
                  >
                    <option value="hybrid">双模（托管登录态 + API）</option>
                    <option value="managed_browser">纯托管已登录网页（9222 Chrome）</option>
                    <option value="api">纯 HTTP API 接口</option>
                  </select>
                </div>
                <div>
                  <label className="font-medium text-slate-600">默认模型名</label>
                  <input
                    value={platForm.default_model}
                    onChange={(e) => setPlatForm({ ...platForm, default_model: e.target.value })}
                    placeholder="如：deepseek-chat / kling-v2"
                    className="input-ceramic mt-1 w-full rounded-lg px-2.5 py-2 font-mono"
                  />
                </div>
                <div>
                  <label className="font-medium text-slate-600">网站登录页 URL（可选）</label>
                  <input
                    value={platForm.web_url}
                    onChange={(e) => setPlatForm({ ...platForm, web_url: e.target.value })}
                    placeholder="https://..."
                    className="input-ceramic mt-1 w-full rounded-lg px-2.5 py-2 font-mono"
                  />
                </div>
                <div>
                  <label className="font-medium text-slate-600">API 接口地址（可选）</label>
                  <input
                    value={platForm.api_endpoint}
                    onChange={(e) => setPlatForm({ ...platForm, api_endpoint: e.target.value })}
                    placeholder="https://api.example.com/v1/chat/completions"
                    className="input-ceramic mt-1 w-full rounded-lg px-2.5 py-2 font-mono"
                  />
                </div>
                <div>
                  <label className="font-medium text-slate-600">API Key（本地 0600 脱敏存储）</label>
                  <input
                    type="password"
                    value={platForm.api_key}
                    onChange={(e) => setPlatForm({ ...platForm, api_key: e.target.value })}
                    placeholder="sk-..."
                    className="input-ceramic mt-1 w-full rounded-lg px-2.5 py-2 font-mono"
                  />
                </div>
              </div>
              <div>
                <label className="font-medium text-slate-600">JSON 请求体模板（支持 &#123;&#123;prompt&#125;&#125; 和 &#123;&#123;model&#125;&#125; 占位符）</label>
                <textarea
                  rows={2}
                  value={platForm.body_template}
                  onChange={(e) => setPlatForm({ ...platForm, body_template: e.target.value })}
                  className="input-ceramic mt-1 w-full rounded-lg p-2 font-mono text-[11px]"
                />
              </div>
              <div className="flex justify-end gap-2">
                <button type="button" onClick={() => setShowAddPlatform(false)} className="btn-ceramic rounded-lg px-3 py-1.5">
                  取消
                </button>
                <button type="submit" disabled={busyKey === 'save_plat'} className="btn-sapphire rounded-lg px-4 py-1.5 font-semibold">
                  保存连接器
                </button>
              </div>
            </form>
          )}

          {/* Platform Cards Grid */}
          <div className="grid grid-cols-1 gap-3.5 md:grid-cols-2 lg:grid-cols-3">
            {platforms.map((p) => {
              const insp = inspectResults[p.id]
              return (
                <div key={p.id} className="studio-panel flex flex-col justify-between rounded-2xl p-4 space-y-3 text-xs">
                  <div className="space-y-1.5">
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <div className="flex items-center gap-1.5">
                          <span className="text-sm font-bold text-slate-900">{p.name}</span>
                          {p.builtin && (
                            <span className="rounded bg-blue-50 px-1.5 py-0.5 text-[10px] font-semibold text-blue-700">
                              预置
                            </span>
                          )}
                        </div>
                        <div className="mt-0.5 truncate font-mono text-[10px] text-slate-400">
                          {p.web_url || p.api_endpoint}
                        </div>
                      </div>
                      {!p.builtin && (
                        <button
                          type="button"
                          onClick={() => removePlatform(p.id)}
                          className="text-slate-400 hover:text-rose-600"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      )}
                    </div>
                    <p className="text-[11px] leading-relaxed text-slate-600">{p.notes || p.login_hint}</p>
                    {insp && (
                      <div className={`rounded-lg border px-2.5 py-1.5 text-[11px] ${
                        insp.tab_found && insp.info?.has_prompt_box
                          ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
                          : 'border-amber-200 bg-amber-50 text-amber-800'
                      }`}>
                        {insp.message}
                      </div>
                    )}
                  </div>

                  <div className="grid grid-cols-2 gap-1.5 pt-1">
                    {p.web_url && (
                      <button
                        type="button"
                        disabled={busyKey === `open:${p.id}`}
                        onClick={() => openManagedSite(p.id)}
                        className="btn-sapphire flex items-center justify-center gap-1 rounded-xl px-2.5 py-1.5 text-[11px] font-semibold"
                      >
                        <Chrome className="h-3.5 w-3.5" /> 托管打开登录页
                      </button>
                    )}
                    {p.web_url && (
                      <button
                        type="button"
                        disabled={busyKey === `inspect:${p.id}`}
                        onClick={() => inspectSite(p.id)}
                        className="btn-ceramic flex items-center justify-center gap-1 rounded-xl px-2.5 py-1.5 text-[11px] font-medium"
                      >
                        <Eye className="h-3.5 w-3.5 text-blue-600" /> 检测登录态
                      </button>
                    )}
                    {p.web_url && (
                      <button
                        type="button"
                        disabled={busyKey === `fill:${p.id}`}
                        onClick={() => fillBrowserPrompt(p.id)}
                        className="btn-ceramic flex items-center justify-center gap-1 rounded-xl px-2.5 py-1.5 text-[11px] font-semibold text-blue-700"
                      >
                        <Send className="h-3.5 w-3.5" /> 填入草稿框
                      </button>
                    )}
                    {p.api_endpoint && (
                      <button
                        type="button"
                        disabled={busyKey === `api:${p.id}`}
                        onClick={() => callPlatformApi(p.id)}
                        className="btn-ceramic flex items-center justify-center gap-1 rounded-xl px-2.5 py-1.5 text-[11px] font-medium"
                      >
                        <PlugZap className="h-3.5 w-3.5 text-emerald-600" /> 直调 API
                      </button>
                    )}
                  </div>
                </div>
              )
            })}
          </div>

          {apiCallResult && (
            <div className="studio-panel rounded-2xl p-4 space-y-2 text-xs">
              <div className="flex items-center justify-between">
                <span className="font-bold text-slate-900">
                  API 调用回执：{apiCallResult.platform_name} (HTTP {apiCallResult.status_code})
                </span>
                <span className={`rounded px-2 py-0.5 font-mono text-[10px] font-bold ${
                  apiCallResult.ok ? 'bg-emerald-100 text-emerald-700' : 'bg-rose-100 text-rose-700'
                }`}>
                  {apiCallResult.ok ? 'SUCCESS' : 'ERROR'}
                </span>
              </div>
              <pre className="max-h-56 overflow-auto rounded-xl bg-slate-900 p-3 font-mono text-[11px] text-sky-100">
                {apiCallResult.response_json
                  ? JSON.stringify(apiCallResult.response_json, null, 2)
                  : apiCallResult.response_text}
              </pre>
            </div>
          )}

          {/* Chrome Extension FAQ & Bridge Status Card */}
          <div className="zx-gradient-hero rounded-2xl p-4 space-y-2 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2 font-bold text-blue-950">
                <Puzzle className="h-4 w-4 text-blue-600" />
                关于登录态托管：是否需要在 Google Chrome 安装插件？
              </div>
              <span className="rounded-full bg-white/80 px-2.5 py-0.5 font-mono text-[10px] font-semibold text-blue-700">
                {extBridge?.extension_packaged ? '内置可选 Chrome 扩展已打包' : '零插件托管模式'}
              </span>
            </div>
            <p className="text-[11px] leading-relaxed text-slate-700">
              {extBridge?.recommendation ||
                '默认无需安装 Chrome 插件：点击上方「托管打开登录页」会启动本机持久化 9222 专属 Chrome，您正常登录一次小冰 / Higgsfield / Liblib 后登录态永久保存，工作台可直接托管调用。'}
            </p>
            {extBridge?.extension_dir && (
              <div className="rounded-xl bg-white/80 px-3 py-2 font-mono text-[11px] text-slate-700">
                可选日常 Chrome 扩展路径（chrome://extensions → 开发者模式 → 加载已解压的扩展程序）：
                <span className="ml-1 font-semibold text-blue-700">{extBridge.extension_dir}</span>
              </div>
            )}
          </div>
        </div>
      )}

      {/* SUB-TAB 2: Skill-Driven Automation Builder & Runner */}
      {subTab === 'skills' && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
          <form onSubmit={buildSkillRecipe} className="studio-panel rounded-2xl p-4 space-y-3 text-xs lg:col-span-5">
            <div className="flex items-center gap-2">
              <Sparkles className="h-4 w-4 text-blue-600" />
              <h3 className="text-sm font-bold text-slate-900">AI 自动搭建跨平台 Skill 工作流</h3>
            </div>
            <p className="text-[11px] text-slate-500">
              选择目标网站/API（如 Higgsfield、Liblib、小冰或您新增的接口），输入 Skill 规则，Gemini 4 将自动编译成可执行的多步自动化 Skill 配方。
            </p>

            <div>
              <label className="font-medium text-slate-700">目标执行平台</label>
              <select
                value={builderPlatId}
                onChange={(e) => setBuilderPlatId(e.target.value)}
                className="input-ceramic mt-1 w-full rounded-lg px-2.5 py-2"
              >
                {platforms.map((p) => (
                  <option key={p.id} value={p.id}>{p.name}</option>
                ))}
              </select>
            </div>

            <div>
              <label className="font-medium text-slate-700">自动化 Skill 名称（可选）</label>
              <input
                value={builderName}
                onChange={(e) => setBuilderName(e.target.value)}
                placeholder="例如：Higgsfield 高潮镜头一键英文转化与填入"
                className="input-ceramic mt-1 w-full rounded-lg px-2.5 py-2"
              />
            </div>

            <div>
              <label className="font-medium text-slate-700">输入 Skill 规则与自动化目标 *</label>
              <textarea
                rows={5}
                required
                value={builderGoal}
                onChange={(e) => setBuilderGoal(e.target.value)}
                placeholder="描述这个 Skill 如何处理提示词并操控目标平台：例如『把七栏分镜压缩为 Higgsfield 电影运镜英文提示词，保留 9:16 竖屏和人物服装一致性，然后打开已登录的 Higgsfield 页面并安全填入输入框』"
                className="input-ceramic mt-1 w-full rounded-xl p-2.5"
              />
            </div>

            <label className="flex items-center gap-2 text-[11px] text-slate-700">
              <input
                type="checkbox"
                checked={builderPreferApi}
                onChange={(e) => setBuilderPreferApi(e.target.checked)}
              />
              若目标平台已配置 API 地址，则优先编译为 API 直调步骤
            </label>

            <button
              type="submit"
              disabled={busyKey === 'build_skill'}
              className="btn-sapphire flex w-full items-center justify-center gap-2 rounded-xl py-2.5 text-xs font-bold"
            >
              {busyKey === 'build_skill' ? <Loader2 className="h-4 w-4 animate-spin" /> : <Wand2 className="h-4 w-4" />}
              使用 Gemini 4 编译自动化 Skill
            </button>
          </form>

          <div className="space-y-3 lg:col-span-7">
            {recipes.map((r) => {
              const rr = runResults[r.id]
              return (
                <div key={r.id} className="studio-panel rounded-2xl p-4 space-y-3 text-xs">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="rounded bg-blue-100 px-2 py-0.5 font-mono text-[10px] font-bold text-blue-700">
                          {r.platform_id}
                        </span>
                        <span className="text-sm font-bold text-slate-900">{r.name}</span>
                      </div>
                      <p className="mt-1 text-[11px] text-slate-600">{r.description}</p>
                    </div>
                    <div className="flex items-center gap-1.5">
                      <button
                        type="button"
                        disabled={busyKey === `run:${r.id}:true`}
                        onClick={() => runSkillRecipe(r.id, true)}
                        className="btn-ceramic flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-[11px] font-medium"
                      >
                        <Code2 className="h-3 w-3" /> 演练预览
                      </button>
                      <button
                        type="button"
                        disabled={busyKey === `run:${r.id}:false`}
                        onClick={() => runSkillRecipe(r.id, false)}
                        className="btn-sapphire flex items-center gap-1 rounded-lg px-3 py-1.5 text-[11px] font-semibold"
                      >
                        {busyKey === `run:${r.id}:false` ? <Loader2 className="h-3 w-3 animate-spin" /> : <Play className="h-3 w-3" />}
                        执行 Skill
                      </button>
                      {!r.builtin && (
                        <button type="button" onClick={() => removeRecipe(r.id)} className="text-slate-400 hover:text-rose-600">
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      )}
                    </div>
                  </div>

                  {/* Pipeline Step Chips */}
                  <div className="flex flex-wrap gap-1.5">
                    {(r.steps || []).map((st, idx) => (
                      <span
                        key={idx}
                        className="surface-recessed rounded-lg px-2.5 py-1 text-[11px] text-slate-700"
                      >
                        <strong className="font-mono text-blue-700">{idx + 1}.</strong> {st.title}
                      </span>
                    ))}
                  </div>

                  {/* Step Execution Logs */}
                  {rr && (
                    <div className="space-y-1.5 rounded-xl border border-blue-200/80 bg-blue-50/40 p-3">
                      <div className="flex items-center justify-between text-[11px] font-semibold">
                        <span className={rr.ok ? 'text-emerald-700' : 'text-amber-700'}>
                          {rr.dry_run ? '演练结果' : '真实执行回执'} · {rr.ok ? '全部步骤成功' : '部分步骤需关注'}
                        </span>
                        <span className="font-mono text-[10px] text-slate-400">{rr.executed_at}</span>
                      </div>
                      {(rr.steps || []).map((st, idx) => (
                        <div key={idx} className="flex items-start gap-2 rounded-lg bg-white/90 px-2.5 py-1.5 text-[11px]">
                          {st.ok ? (
                            <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-600" />
                          ) : (
                            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-rose-600" />
                          )}
                          <div className="min-w-0 flex-1">
                            <div className="font-semibold text-slate-800">{st.title}</div>
                            <div className="whitespace-pre-wrap break-words text-slate-600">
                              {st.error || st.output}
                            </div>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )
            })}
          </div>
        </div>
      )}

      {/* SUB-TAB 3: Dedicated Xiaoice V4.6 Gate 2 */}
      {subTab === 'xiaoice' && (
        <Gate2XiaoiceTab
          projectId={projectId}
          project={project}
          segments={segments}
          onRefresh={onRefresh}
        />
      )}
    </div>
  )
}
