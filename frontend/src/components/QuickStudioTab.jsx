import React, { useEffect, useRef, useState } from 'react'
import {
  Sparkles,
  Upload,
  Image as ImageIcon,
  Link2,
  Trash2,
  Play,
  Square,
  CheckCircle2,
  AlertTriangle,
  Copy,
  Send,
  Cpu,
  Wrench,
  Loader2,
  FileText,
  Zap,
  Globe,
  RefreshCw,
} from 'lucide-react'
import { api, apiUpload, imageUrl, streamSse } from '../api'

export default function QuickStudioTab({
  projectId,
  projectDetail,
  agyStatus,
  health,
  currentUser,
  onOpenAccount,
  onSendToAutomation,
  onRefresh,
}) {
  const [provider, setProvider] = useState(health?.llm?.provider || 'antigravity_cli')
  const [model, setModel] = useState(health?.llm?.director_model || 'gemini-4-neon-medium')
  const [outputMode, setOutputMode] = useState('v46_seven_col')
  const [segmentId, setSegmentId] = useState('')
  const [scriptText, setScriptText] = useState('')
  const [extraInstr, setExtraInstr] = useState('')
  const [autoReview, setAutoReview] = useState(true)
  const [autoRepair, setAutoRepair] = useState(false)

  // Uploaded images (batch multi-file) & link documents
  const [imgCategory, setImgCategory] = useState('scenes')
  const [uploadedAssets, setUploadedAssets] = useState([])
  const [selectedAssetPaths, setSelectedAssetPaths] = useState(new Set())
  const [links, setLinks] = useState([])
  const [linkUrl, setLinkUrl] = useState('')
  const [linkLabel, setLinkLabel] = useState('')
  const [linkManualText, setLinkManualText] = useState('')
  const [showManualLinkBox, setShowManualLinkBox] = useState(false)

  // Streaming & result state
  const [streaming, setStreaming] = useState(false)
  const [streamStage, setStreamStage] = useState('')
  const [streamChars, setStreamChars] = useState(0)
  const [streamElapsed, setStreamElapsed] = useState(0)
  const [promptOutput, setPromptOutput] = useState('')
  const [runResult, setRunResult] = useState(null)

  const [probeBusy, setProbeBusy] = useState(false)
  const [probeResult, setProbeResult] = useState(null)
  const [busyUpload, setBusyUpload] = useState(false)
  const [busyLink, setBusyLink] = useState(false)
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')

  const scriptInputRef = useRef(null)
  const imgInputRef = useRef(null)
  const abortRef = useRef(null)

  const availableModels = agyStatus?.models?.length
    ? agyStatus.models
    : [
        { id: 'gemini-4-neon-medium', label: 'Gemini 4 Neon (Medium) · 导演写稿推荐' },
        { id: 'gemini-4-neon-high', label: 'Gemini 4 Neon (High) · 高难复杂任务' },
        { id: 'gemini-4-carbon-medium', label: 'Gemini 4 Carbon (Medium) · 深度精修' },
        { id: 'gemini-4-hydrogen-medium', label: 'Gemini 4 Hydrogen (Medium) · 极速快审' },
        { id: 'claude-sonnet-5-5-medium', label: 'Claude Sonnet 5.5 (Medium)' },
      ]

  useEffect(() => {
    if (health?.llm?.provider) setProvider(health.llm.provider)
    if (health?.llm?.director_model) setModel(health.llm.director_model)
  }, [health?.llm?.provider, health?.llm?.director_model])

  async function loadProjectLinksAndLocalImages() {
    if (!projectId) return
    const [linksRes, assetsRes] = await Promise.all([
      api(`/api/projects/${projectId}/links`).catch(() => ({ links: [] })),
      api(`/api/projects/${projectId}/assets`).catch(() => null),
    ])
    setLinks(linksRes.links || [])
    const localFiles = assetsRes?.local_files || {}
    const merged = [
      ...(localFiles.scenes || []).map((f) => ({ ...f, category: '场景资产', asset_name: f.name })),
      ...(localFiles.props || []).map((f) => ({ ...f, category: '道具资产', asset_name: f.name })),
      ...(localFiles.cast || []).map((f) => ({ ...f, category: '人设图', asset_name: f.name })),
    ]
    if (merged.length > 0 && uploadedAssets.length === 0) {
      setUploadedAssets(merged.slice(0, 24))
    }
  }

  useEffect(() => {
    setUploadedAssets([])
    setSelectedAssetPaths(new Set())
    loadProjectLinksAndLocalImages()
  }, [projectId])

  async function probeGemini4() {
    setProbeBusy(true)
    setProbeResult(null)
    setErr('')
    try {
      const res = await api('/api/agy/probe', {
        method: 'POST',
        body: JSON.stringify({ model }),
      })
      setProbeResult(res)
      setMsg(res.message)
    } catch (e) {
      setProbeResult({ ok: false, message: e.message })
      setErr(`模型推理实测失败：${e.message}`)
    } finally {
      setProbeBusy(false)
    }
  }

  async function handleScriptUpload(file) {
    if (!file || !projectId) return
    setBusyUpload(true)
    setErr('')
    setMsg('')
    try {
      const fd = new FormData()
      fd.append('file', file)
      fd.append('auto_parse', 'true')
      const res = await apiUpload(`/api/projects/${projectId}/upload/script`, fd)
      // Also read text preview if .md/.txt so user sees it right in the editor
      if (/\.(md|txt|markdown)$/i.test(file.name)) {
        const txt = await file.text()
        setScriptText(txt.slice(0, 20000))
      } else {
        setScriptText(`（已导入 Word 剧本：${file.name}，共 ${res.char_count} 字，系统将自动读取完整解析正文进行推理）`)
      }
      setMsg(`剧本「${file.name}」已上传并自动完成 0-Token 拆段（${res.char_count.toLocaleString()} 字）`)
      onRefresh?.()
    } catch (e) {
      setErr(`剧本上传失败：${e.message}`)
    } finally {
      setBusyUpload(false)
    }
  }

  async function handleMultiImageUpload(fileList) {
    if (!fileList?.length || !projectId) return
    setBusyUpload(true)
    setErr('')
    setMsg('')
    try {
      const uploaded = []
      for (const file of Array.from(fileList)) {
        const fd = new FormData()
        fd.append('file', file)
        fd.append('category', imgCategory)
        fd.append('asset_name', file.name.replace(/\.[^.]+$/, ''))
        const res = await apiUpload(`/api/projects/${projectId}/upload/asset`, fd)
        uploaded.push({
          filename: res.filename,
          asset_name: res.filename,
          path: res.path,
          category: res.category,
          width: res.width,
          height: res.height,
        })
      }
      setUploadedAssets((prev) => [...uploaded, ...prev])
      setSelectedAssetPaths((prev) => {
        const next = new Set(prev)
        uploaded.forEach((u) => next.add(u.path))
        return next
      })
      setMsg(`成功上传 ${uploaded.length} 张资产参考图并自动勾选挂载到本次推理！`)
      onRefresh?.()
    } catch (e) {
      setErr(`图片上传失败：${e.message}`)
    } finally {
      setBusyUpload(false)
    }
  }

  function toggleAssetSelection(path) {
    setSelectedAssetPaths((prev) => {
      const next = new Set(prev)
      if (next.has(path)) next.delete(path)
      else next.add(path)
      return next
    })
  }

  async function handleIngestLink(e) {
    e.preventDefault()
    if (!linkUrl.trim() || !projectId) return
    setBusyLink(true)
    setErr('')
    setMsg('')
    try {
      const res = await api(`/api/projects/${projectId}/links`, {
        method: 'POST',
        body: JSON.stringify({
          url: linkUrl.trim(),
          label: linkLabel.trim(),
          manual_content: linkManualText.trim(),
          prefer_cdp: true,
        }),
      })
      setLinks((prev) => [res.link, ...prev.filter((x) => x.id !== res.link.id)])
      setLinkUrl('')
      setLinkLabel('')
      setLinkManualText('')
      setShowManualLinkBox(false)
      setMsg(
        `参考链接「${res.link.title}」已挂载（抓取 ${res.link.char_count} 字` +
          (res.link.warning ? `；提示：${res.link.warning}` : '') +
          '）'
      )
    } catch (e2) {
      setErr(`链接挂载失败：${e2.message}`)
    } finally {
      setBusyLink(false)
    }
  }

  async function removeLink(linkId) {
    try {
      await api(`/api/projects/${projectId}/links/${linkId}`, { method: 'DELETE' })
      setLinks((prev) => prev.filter((x) => x.id !== linkId))
    } catch (e) {
      setErr(`删除链接失败：${e.message}`)
    }
  }

  async function runQuickGenerate({ repairNow = false } = {}) {
    if (!projectId) {
      setErr('请先在顶部选择或创建一个剧目项目')
      return
    }
    setStreaming(true)
    setErr('')
    setMsg('')
    setStreamStage('正在连接推理模型...')
    setStreamChars(0)
    setStreamElapsed(0)
    if (!repairNow) {
      setPromptOutput('')
      setRunResult(null)
    }

    const chosenAssets = uploadedAssets.filter((a) => selectedAssetPaths.has(a.path))
    const ctrl = new AbortController()
    abortRef.current = ctrl

    try {
      const finalRes = await streamSse(
        `/api/projects/${projectId}/stream/quick-studio/run`,
        {
          script_text: scriptText.startsWith('（已导入 Word 剧本') ? '' : scriptText,
          segment_id: segmentId.trim(),
          output_mode: outputMode,
          extra_instructions: repairNow
            ? `${extraInstr}\n\n请重点按上一轮复查建议逐项修正以下问题：\n${(runResult?.suggestions || [])
                .map((s, i) => `${i + 1}. [${s.severity}] ${s.target}: ${s.issue} -> ${s.suggestion}`)
                .join('\n')}`
            : extraInstr,
          asset_images: chosenAssets,
          include_project_links: true,
          provider_override: provider,
          model_override: model,
          auto_review: autoReview,
          auto_repair: repairNow || autoRepair,
        },
        {
          signal: ctrl.signal,
          onEvent: (ev) => {
            if (ev.event === 'status') {
              setStreamStage(ev.message || '正在推理...')
            } else if (ev.event === 'delta') {
              setPromptOutput((prev) => prev + (ev.delta || ''))
              setStreamChars(ev.chars || 0)
              setStreamElapsed(ev.elapsed_seconds || 0)
            }
          },
        }
      )
      if (finalRes) {
        setPromptOutput(finalRes.content || '')
        setRunResult(finalRes)
        setMsg(
          `提示词生成完毕（${finalRes.model} · ${finalRes.asset_count} 张资产图 · ${finalRes.link_count} 份链接文档）` +
            (finalRes.review ? `，独立复查得分 ${finalRes.review.total_score}/100！` : '！')
        )
        onRefresh?.()
      }
    } catch (e) {
      if (e.name === 'AbortError') {
        setMsg('已手动停止推理流式生成')
      } else {
        setErr(`生成失败：${e.message}`)
      }
    } finally {
      setStreaming(false)
      setStreamStage('')
      abortRef.current = null
    }
  }

  function copyPrompt() {
    if (!promptOutput) return
    navigator.clipboard?.writeText(promptOutput).then(() => setMsg('已复制完整提示词到剪贴板')).catch(() => {})
  }

  return (
    <div className="space-y-4">
      {/* Top Direct Inference & Account Hero Bar */}
      <div className="zx-gradient-hero rounded-2xl p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="flex items-center gap-2">
              <span className="rounded-full bg-blue-600 px-2.5 py-0.5 text-[10px] font-bold text-white">
                一站直出
              </span>
              <h2 className="text-sm font-bold text-slate-900">
                极速高自由度创作台 · 剧本 + 多图资产 + 链接文档 → 自动生成提示词 &amp; 复查建议
              </h2>
            </div>
            <p className="mt-0.5 text-xs text-slate-600">
              直连您本机登录的 Google / Antigravity Gemini 4 推理模型（已修复 --effort 参数冲突），直接上传剧本/多张资产图或贴入文档链接即可处理高复杂度分镜与提示词任务。
            </p>
          </div>
          {!currentUser && (
            <button
              type="button"
              onClick={onOpenAccount}
              className="btn-sapphire flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-semibold"
            >
              <Sparkles className="h-3.5 w-3.5" /> 登录 Google / 创建账号
            </button>
          )}
        </div>

        {/* Model Selector & Real Inference Probe */}
        <div className="grid grid-cols-1 gap-2.5 md:grid-cols-12 text-xs">
          <div className="md:col-span-3">
            <label className="text-[11px] font-medium text-slate-600">推理引擎</label>
            <select
              value={provider}
              onChange={(e) => setProvider(e.target.value)}
              className="input-ceramic mt-1 w-full rounded-xl px-2.5 py-2 font-medium"
            >
              <option value="antigravity_cli">Antigravity Gemini 4 额度（本机 Google 账号）</option>
              <option value="gemini">Google Gemini 官方 API Key</option>
              <option value="openai_compatible">OpenAI 兼容接口</option>
            </select>
          </div>

          <div className="md:col-span-4">
            <label className="text-[11px] font-medium text-slate-600">
              推理模型 {agyStatus?.gemini_weekly_remaining && provider === 'antigravity_cli' && (
                <span className="ml-1 rounded bg-emerald-100 px-1.5 py-0.5 font-mono text-[10px] font-bold text-emerald-700">
                  周余量 {agyStatus.gemini_weekly_remaining}
                </span>
              )}
            </label>
            {provider === 'antigravity_cli' ? (
              <select
                value={model}
                onChange={(e) => setModel(e.target.value)}
                className="input-ceramic mt-1 w-full rounded-xl px-2.5 py-2 font-mono text-blue-700"
              >
                {availableModels.map((m) => (
                  <option key={m.id} value={m.id}>{m.label || m.id}</option>
                ))}
              </select>
            ) : (
              <input
                value={model}
                onChange={(e) => setModel(e.target.value)}
                className="input-ceramic mt-1 w-full rounded-xl px-2.5 py-2 font-mono"
              />
            )}
          </div>

          <div className="md:col-span-3">
            <label className="text-[11px] font-medium text-slate-600">输出格式模式</label>
            <select
              value={outputMode}
              onChange={(e) => setOutputMode(e.target.value)}
              className="input-ceramic mt-1 w-full rounded-xl px-2.5 py-2 font-medium"
            >
              <option value="v46_seven_col">V4.6 标准七栏提示词（30s + 硬检）</option>
              <option value="free_complex">高自由度复杂提示词（不限栏位）</option>
            </select>
          </div>

          <div className="flex items-end md:col-span-2">
            <button
              type="button"
              disabled={probeBusy || provider !== 'antigravity_cli'}
              onClick={probeGemini4}
              className="btn-ceramic flex w-full items-center justify-center gap-1.5 rounded-xl px-3 py-2 text-xs font-semibold text-blue-700 disabled:opacity-50"
              title="真实调用一次 Gemini 4 验证推理链路是否通畅"
            >
              {probeBusy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Cpu className="h-3.5 w-3.5" />}
              实测模型连通
            </button>
          </div>
        </div>

        {probeResult && (
          <div className={`rounded-xl border px-3 py-2 text-xs ${
            probeResult.ok ? 'border-emerald-200 bg-emerald-50 text-emerald-800' : 'border-rose-200 bg-rose-50 text-rose-800'
          }`}>
            {probeResult.message} {probeResult.reply ? `（返回：${probeResult.reply}）` : ''}
          </div>
        )}
      </div>

      {msg && <div className="rounded-xl border border-blue-200 bg-blue-50/90 px-4 py-2.5 text-xs text-blue-800">{msg}</div>}
      {err && <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs text-rose-800">{err}</div>}

      {/* Main Two-Column Direct Operation Canvas */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        {/* LEFT: Direct Multi-Modal Input Deck (Script + Asset Images + Reference Links) */}
        <div className="space-y-3.5 lg:col-span-5">
          {/* 1. Script Upload or Direct Paste */}
          <div className="studio-panel rounded-2xl p-4 space-y-2.5 text-xs">
            <div className="flex items-center justify-between">
              <span className="flex items-center gap-1.5 font-semibold text-slate-900">
                <FileText className="h-4 w-4 text-blue-600" /> 1. 上传或粘贴剧本 / 创意需求
              </span>
              <input
                ref={scriptInputRef}
                type="file"
                accept=".md,.txt,.docx,.markdown"
                className="hidden"
                onChange={(e) => handleScriptUpload(e.target.files?.[0])}
              />
              <button
                type="button"
                disabled={busyUpload}
                onClick={() => scriptInputRef.current?.click()}
                className="btn-ceramic flex items-center gap-1 rounded-lg px-2.5 py-1 text-[11px] font-semibold text-blue-700"
              >
                <Upload className="h-3 w-3" /> 上传剧本 (.md/.txt/.docx)
              </button>
            </div>
            <textarea
              rows={5}
              value={scriptText}
              onChange={(e) => setScriptText(e.target.value)}
              placeholder={
                projectDetail?.project?.script_path
                  ? `已绑定项目原剧本（留空将自动读取绑定剧本），也可直接在此粘贴本场/本段剧本或复杂创作需求...`
                  : '点击右上角上传剧本文件，或直接在此粘贴剧本正文、对白与分场剧情...'
              }
              className="input-ceramic w-full rounded-xl p-2.5 text-xs leading-relaxed"
            />
          </div>

          {/* 2. Multi-Image Asset Uploader */}
          <div className="studio-panel rounded-2xl p-4 space-y-2.5 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="flex items-center gap-1.5 font-semibold text-slate-900">
                <ImageIcon className="h-4 w-4 text-blue-600" /> 2. 上传对应资产图（支持多选）
              </span>
              <div className="flex items-center gap-1.5">
                <select
                  value={imgCategory}
                  onChange={(e) => setImgCategory(e.target.value)}
                  className="input-ceramic rounded-lg px-2 py-1 text-[11px]"
                >
                  <option value="scenes">场景图</option>
                  <option value="cast">人设图</option>
                  <option value="props">道具图</option>
                </select>
                <input
                  ref={imgInputRef}
                  type="file"
                  accept="image/png,image/jpeg,image/webp"
                  multiple
                  className="hidden"
                  onChange={(e) => handleMultiImageUpload(e.target.files)}
                />
                <button
                  type="button"
                  disabled={busyUpload}
                  onClick={() => imgInputRef.current?.click()}
                  className="btn-sapphire flex items-center gap-1 rounded-lg px-2.5 py-1 text-[11px] font-semibold"
                >
                  <Upload className="h-3 w-3" /> 上传图片
                </button>
              </div>
            </div>

            {uploadedAssets.length > 0 ? (
              <div className="grid max-h-44 grid-cols-3 gap-2 overflow-y-auto pr-0.5">
                {uploadedAssets.map((a) => {
                  const picked = selectedAssetPaths.has(a.path)
                  return (
                    <button
                      key={a.path}
                      type="button"
                      onClick={() => toggleAssetSelection(a.path)}
                      className={`group relative overflow-hidden rounded-xl border text-left transition ${
                        picked ? 'border-blue-600 ring-2 ring-blue-500/25' : 'border-slate-200 hover:border-blue-300'
                      }`}
                    >
                      <img
                        src={imageUrl(a.path)}
                        alt={a.asset_name || a.filename}
                        className="h-20 w-full object-cover"
                      />
                      <div className="bg-white/95 px-1.5 py-1">
                        <div className="truncate text-[10px] font-semibold text-slate-800">{a.asset_name || a.filename}</div>
                        <div className="text-[9px] text-slate-400">{a.category}</div>
                      </div>
                      {picked && (
                        <span className="absolute right-1 top-1 rounded-full bg-blue-600 p-0.5 text-white shadow">
                          <CheckCircle2 className="h-3 w-3" />
                        </span>
                      )}
                    </button>
                  )
                })}
              </div>
            ) : (
              <div className="surface-recessed rounded-xl py-4 text-center text-[11px] text-slate-500">
                点击「上传图片」选择一张或多张场景 / 人设 / 道具参考图（点击缩略图勾选挂载）
              </div>
            )}
          </div>

          {/* 3. Reference Document Links */}
          <div className="studio-panel rounded-2xl p-4 space-y-2.5 text-xs">
            <div className="flex items-center justify-between">
              <span className="flex items-center gap-1.5 font-semibold text-slate-900">
                <Link2 className="h-4 w-4 text-blue-600" /> 3. 挂载参考链接文档（飞书 / Notion / 网页）
              </span>
              <button
                type="button"
                onClick={() => setShowManualLinkBox((v) => !v)}
                className="text-[11px] font-medium text-blue-600 hover:underline"
              >
                {showManualLinkBox ? '收起手动摘要' : '+ 手动贴文档摘要'}
              </button>
            </div>

            <form onSubmit={handleIngestLink} className="space-y-2">
              <div className="flex gap-1.5">
                <input
                  type="url"
                  required
                  value={linkUrl}
                  onChange={(e) => setLinkUrl(e.target.value)}
                  placeholder="https://... 粘贴飞书文档 / 设定表 / 参考资料链接"
                  className="input-ceramic flex-1 rounded-lg px-2.5 py-1.5 text-xs"
                />
                <button
                  type="submit"
                  disabled={busyLink}
                  className="btn-ceramic flex items-center gap-1 rounded-lg px-3 py-1.5 text-xs font-semibold text-blue-700"
                >
                  {busyLink ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Globe className="h-3.5 w-3.5" />}
                  挂载
                </button>
              </div>
              <input
                value={linkLabel}
                onChange={(e) => setLinkLabel(e.target.value)}
                placeholder="可选：文档备注标题（如：第1集场景与服装设定表）"
                className="input-ceramic w-full rounded-lg px-2.5 py-1.5 text-[11px]"
              />
              {showManualLinkBox && (
                <textarea
                  rows={3}
                  value={linkManualText}
                  onChange={(e) => setLinkManualText(e.target.value)}
                  placeholder="如果目标链接需要权限且未在 9222 浏览器打开，可直接粘贴关键文字摘录..."
                  className="input-ceramic w-full rounded-lg p-2 text-[11px]"
                />
              )}
            </form>

            {links.length > 0 && (
              <div className="max-h-36 space-y-1.5 overflow-y-auto">
                {links.map((lk) => (
                  <div key={lk.id} className="surface-recessed flex items-center justify-between gap-2 rounded-lg px-2.5 py-1.5">
                    <div className="min-w-0">
                      <div className="truncate font-semibold text-slate-800">{lk.title}</div>
                      <div className="truncate font-mono text-[10px] text-slate-500">
                        {lk.char_count}字 · {lk.source_mode || lk.source_method} · {lk.url}
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() => removeLink(lk.id)}
                      className="text-slate-400 hover:text-rose-600"
                      title="移除链接"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* 4. Instructions & Launch */}
          <div className="studio-panel rounded-2xl p-4 space-y-3 text-xs">
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="text-[11px] font-medium text-slate-600">可选：写入集段号</label>
                <input
                  value={segmentId}
                  onChange={(e) => setSegmentId(e.target.value.toUpperCase())}
                  placeholder="如 EP01-S01（留空存草稿）"
                  className="input-ceramic mt-1 w-full rounded-lg px-2.5 py-1.5 font-mono text-xs"
                />
              </div>
              <div className="flex flex-col justify-end gap-1.5 pb-1">
                <label className="flex items-center gap-1.5 text-[11px] font-medium text-slate-700">
                  <input type="checkbox" checked={autoReview} onChange={(e) => setAutoReview(e.target.checked)} />
                  生成后自动独立复查并给建议
                </label>
                <label className="flex items-center gap-1.5 text-[11px] font-medium text-slate-700">
                  <input type="checkbox" checked={autoRepair} onChange={(e) => setAutoRepair(e.target.checked)} />
                  未达 95 分自动返修 1 轮
                </label>
              </div>
            </div>

            <textarea
              rows={2}
              value={extraInstr}
              onChange={(e) => setExtraInstr(e.target.value)}
              placeholder="补充导演指令 / 运镜风格 / 目标平台偏好（如：正面特写突出女主微表情、适配 Higgsfield 电影运镜...）"
              className="input-ceramic w-full rounded-xl p-2.5 text-xs"
            />

            <div className="flex gap-2">
              {!streaming ? (
                <button
                  type="button"
                  onClick={() => runQuickGenerate({ repairNow: false })}
                  className="btn-sapphire flex flex-1 items-center justify-center gap-2 rounded-xl py-2.5 text-xs font-bold"
                >
                  <Play className="h-4 w-4" /> 自动生成提示词 + 智能复查建议
                </button>
              ) : (
                <button
                  type="button"
                  onClick={() => abortRef.current?.abort()}
                  className="flex flex-1 items-center justify-center gap-2 rounded-xl bg-rose-600 py-2.5 text-xs font-bold text-white"
                >
                  <Square className="h-3.5 w-3.5" /> 停止生成 ({streamChars}字 · {streamElapsed}s)
                </button>
              )}
            </div>
          </div>
        </div>

        {/* RIGHT: Live Prompt Output & Actionable Review Suggestions */}
        <div className="space-y-4 lg:col-span-7">
          <div className="studio-panel rounded-2xl p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-2.5">
              <div className="flex items-center gap-2">
                <Zap className={`h-4 w-4 ${streaming ? 'text-blue-600 animate-pulse' : 'text-blue-600'}`} />
                <span className="text-sm font-bold text-slate-900">实时生成的提示词正文</span>
                {streaming && (
                  <span className="rounded-full bg-blue-50 px-2.5 py-0.5 font-mono text-[10px] font-semibold text-blue-700">
                    {streamStage} · {streamChars}字 · {streamElapsed}s
                  </span>
                )}
              </div>
              <div className="flex flex-wrap items-center gap-1.5">
                <button
                  type="button"
                  disabled={!promptOutput}
                  onClick={copyPrompt}
                  className="btn-ceramic flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-[11px] font-medium disabled:opacity-40"
                >
                  <Copy className="h-3 w-3" /> 复制正文
                </button>
                <button
                  type="button"
                  disabled={!promptOutput}
                  onClick={() => onSendToAutomation?.(promptOutput)}
                  className="btn-sapphire flex items-center gap-1 rounded-lg px-3 py-1.5 text-[11px] font-semibold disabled:opacity-40"
                >
                  <Send className="h-3 w-3" /> 发送到小冰 / Higgsfield / Liblib 执行
                </button>
              </div>
            </div>

            <textarea
              rows={17}
              value={promptOutput}
              onChange={(e) => setPromptOutput(e.target.value)}
              placeholder="点击左侧「自动生成提示词 + 智能复查建议」，Gemini 4 将在此逐字流式输出可直接执行的提示词，您可以随时直接编辑..."
              className="input-ceramic w-full rounded-xl p-3.5 font-mono text-xs leading-relaxed text-slate-800"
            />

            {runResult?.auto_fixes?.length > 0 && (
              <div className="rounded-xl border border-emerald-200 bg-emerald-50/70 px-3 py-2 text-[11px] text-emerald-800">
                <strong>0-Token 预清洗已自动修复：</strong> {runResult.auto_fixes.join(' · ')}
              </div>
            )}
          </div>

          {/* Review & Actionable Improvement Suggestions Card */}
          <div className="studio-panel rounded-2xl p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                {runResult?.review?.passed ? (
                  <CheckCircle2 className="h-4 w-4 text-emerald-600" />
                ) : (
                  <AlertTriangle className="h-4 w-4 text-amber-600" />
                )}
                <h3 className="text-sm font-bold text-slate-900">自动复查报告与修改建议</h3>
                {runResult?.review && (
                  <span className={`rounded-full px-2.5 py-0.5 font-mono text-xs font-bold ${
                    runResult.review.passed
                      ? 'bg-emerald-100 text-emerald-800'
                      : 'bg-amber-100 text-amber-800'
                  }`}>
                    {runResult.review.total_score} / 100 · {runResult.review.passed ? '复查通过' : '建议优化'}
                  </span>
                )}
              </div>

              {runResult?.suggestions?.length > 0 && (
                <button
                  type="button"
                  disabled={streaming}
                  onClick={() => runQuickGenerate({ repairNow: true })}
                  className="btn-sapphire flex items-center gap-1.5 rounded-xl px-3 py-1.5 text-xs font-semibold"
                >
                  <Wrench className="h-3.5 w-3.5" /> 按建议一键自动返修
                </button>
              )}
            </div>

            {runResult?.review ? (
              <div className="space-y-3 text-xs">
                <div className="surface-recessed rounded-xl p-3 text-slate-700 leading-relaxed">
                  {runResult.review.summary || '复查完成。'}
                </div>

                {runResult.review.strengths?.length > 0 && (
                  <div className="flex flex-wrap gap-1.5">
                    {runResult.review.strengths.map((st, idx) => (
                      <span key={idx} className="rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-0.5 text-[11px] text-emerald-700">
                        ✓ {st}
                      </span>
                    ))}
                  </div>
                )}

                {runResult.suggestions?.length > 0 ? (
                  <div className="space-y-2">
                    <div className="text-[11px] font-semibold text-slate-600">
                      逐条复查改进建议（共 {runResult.suggestions.length} 条）：
                    </div>
                    {runResult.suggestions.map((sg, idx) => (
                      <div key={idx} className="studio-card rounded-xl p-3 space-y-1">
                        <div className="flex items-center gap-2">
                          <span className={`rounded px-1.5 py-0.5 font-mono text-[10px] font-bold ${
                            sg.severity === 'P0'
                              ? 'bg-rose-100 text-rose-700'
                              : sg.severity === 'P1'
                              ? 'bg-amber-100 text-amber-800'
                              : 'bg-blue-100 text-blue-700'
                          }`}>
                            {sg.severity || '建议'}
                          </span>
                          <span className="font-semibold text-slate-900">{sg.target || '整体'}</span>
                        </div>
                        <div className="text-slate-700">问题：{sg.issue}</div>
                        <div className="font-medium text-blue-700">建议：{sg.suggestion}</div>
                      </div>
                    ))}
                  </div>
                ) : (
                  <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-3.5 py-2.5 text-emerald-800">
                    复查零阻断问题！当前提示词可直接投入目标平台生成或导出交付。
                  </div>
                )}
              </div>
            ) : (
              <div className="surface-recessed rounded-xl py-8 text-center text-xs text-slate-400">
                生成提示词后，系统将自动执行 0-Token 硬检 + 独立导演复查，并在此列出逐条可执行的修改建议。
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
