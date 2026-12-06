import React, { useEffect, useMemo, useRef, useState } from 'react'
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
  ChevronDown,
  ChevronRight,
  Sliders,
  Save,
  BrainCircuit,
  LayoutList,
  AlignLeft,
} from 'lucide-react'
import { api, apiUpload, imageUrl, streamSse } from '../api'

const SAMPLE_SCRIPT_SNIPPET = `【第1集·第1场】雨夜陆氏集团顶层落地窗前（夜·内）
人物：沈清歌（24岁，白月光清冷感，穿剪裁利落的雾霾蓝丝质风衣）、陆景深（28岁，深灰高定西装，指尖夹着一枚裂纹银质怀表）。
剧情与动作：
窗外暴雨电闪，霓虹蓝光映在玻璃水痕上。沈清歌推门而入，高跟鞋定格在反光大理石地面，抬眸直视陆景深，将一份染雨的股权转让书轻轻推到黑曜石长桌上。
沈清歌（冷静克制，嘴角微挑）："三年契约到期，陆总，签字吧，从此两清。"
陆景深瞳孔微缩，握紧裂纹怀表上前一步，低沉开口："你以为走出这扇门，当年的真相就会被雨水抹平吗？"`

const CATEGORY_LABELS = {
  cast: '人物',
  scenes: '场景',
  props: '道具',
}

function normalizeCategoryKey(cat) {
  const raw = String(cat || '').toLowerCase()
  if (raw.includes('cast') || raw.includes('人')) return 'cast'
  if (raw.includes('prop') || raw.includes('道')) return 'props'
  return 'scenes'
}

function parsePromptSections(text) {
  if (!text || !text.trim()) return []
  const lines = text.split('\n')
  const sections = []
  let current = null

  for (const line of lines) {
    const bracketMatch = line.match(/^\s*【([^】]{1,28})】(.*)$/)
    const mdMatch = line.match(/^\s*#{1,3}\s+(.+)$/)
    if (bracketMatch) {
      if (current) sections.push(current)
      current = {
        title: bracketMatch[1].trim(),
        body: bracketMatch[2] ? bracketMatch[2].trim() : '',
      }
    } else if (mdMatch) {
      if (current) sections.push(current)
      current = {
        title: mdMatch[1].trim(),
        body: '',
      }
    } else if (current) {
      current.body = current.body ? `${current.body}\n${line}` : line
    } else if (line.trim()) {
      current = { title: '导语与核心设定', body: line }
    }
  }
  if (current) sections.push(current)
  return sections
}

export default function QuickStudioTab({
  projectId,
  projectDetail,
  agyStatus,
  health,
  currentUser,
  incomingSkillInstruction = '',
  onOpenAccount,
  onSendToAutomation,
  onRefresh,
}) {
  // Step 1: Reasoning Engine & Creation Freedom
  const [provider, setProvider] = useState(() => {
    const p = health?.llm?.provider
    if (!p || p === 'antigravity_cli') return 'google_account_gemini4'
    return p
  })
  const [model, setModel] = useState(health?.llm?.director_model || 'gemini-4-neon-medium')
  const [outputMode, setOutputMode] = useState('high_freedom')
  const [freedomLevel, setFreedomLevel] = useState(0.78)
  const [customBaseUrl, setCustomBaseUrl] = useState('')
  const [customApiKey, setCustomApiKey] = useState('')
  const [customSystemPrompt, setCustomSystemPrompt] = useState('')
  const [showAdvancedDirector, setShowAdvancedDirector] = useState(false)

  // Step 2: Multimodal Script + Asset Images + Reference Links
  const [segmentId, setSegmentId] = useState('EP01-S01')
  const [scriptText, setScriptText] = useState('')
  const [scriptDragOver, setScriptDragOver] = useState(false)
  const [imgDragOver, setImgDragOver] = useState(false)
  const [extraInstr, setExtraInstr] = useState('')
  const [autoReview, setAutoReview] = useState(true)
  const [autoRepair, setAutoRepair] = useState(false)

  const [imgCategory, setImgCategory] = useState('cast')
  const [uploadedAssets, setUploadedAssets] = useState([])
  const [selectedAssetPaths, setSelectedAssetPaths] = useState(new Set())

  const [links, setLinks] = useState([])
  const [linkUrl, setLinkUrl] = useState('')
  const [linkLabel, setLinkLabel] = useState('')
  const [linkManualText, setLinkManualText] = useState('')
  const [showManualLinkBox, setShowManualLinkBox] = useState(false)

  // Step 3: Streaming Generation, Reasoning Chain & Review Polish
  const [streaming, setStreaming] = useState(false)
  const [polishing, setPolishing] = useState(false)
  const [syncingSegment, setSyncingSegment] = useState(false)
  const [streamStage, setStreamStage] = useState('')
  const [streamChars, setStreamChars] = useState(0)
  const [streamElapsed, setStreamElapsed] = useState(0)
  const [reasoningTrace, setReasoningTrace] = useState('')
  const [showReasoning, setShowReasoning] = useState(true)
  const [promptViewMode, setPromptViewMode] = useState('editor') // editor | cards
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

  const availableModels = useMemo(() => {
    if (provider === 'simulated_reasoning') {
      return [
        { id: 'zx-director-sim-v4', label: 'ZX 模拟推理导演引擎 V4 · 零延迟深度思维链' },
        { id: 'zx-cinema-blocking-sim', label: 'ZX 模拟推理 · 三维场面调度与镜头精修' },
      ]
    }
    if (provider === 'google_account_gemini4' || provider === 'antigravity_cli') {
      return agyStatus?.models?.length
        ? agyStatus.models
        : [
            { id: 'gemini-4-neon-medium', label: 'Gemini 4 Neon (Medium) · 导演主推推理模型' },
            { id: 'gemini-4-neon-high', label: 'Gemini 4 Neon (High) · 超复杂多图长镜头推理' },
            { id: 'gemini-4-carbon-medium', label: 'Gemini 4 Carbon (Medium) · 深度文学精修' },
            { id: 'gemini-4-hydrogen-medium', label: 'Gemini 4 Hydrogen (Medium) · 极速快审' },
            { id: 'gemini-2.5-pro', label: 'Gemini 2.5 Pro · Google 账号自动回退链' },
          ]
    }
    if (provider === 'gemini') {
      return [
        { id: 'gemini-2.5-pro', label: 'gemini-2.5-pro (Google GenAI SDK)' },
        { id: 'gemini-4-neon', label: 'gemini-4-neon (Interactions API)' },
        { id: 'gemini-2.5-flash', label: 'gemini-2.5-flash (高速多模态)' },
      ]
    }
    return []
  }, [provider, agyStatus?.models])

  useEffect(() => {
    if (incomingSkillInstruction) {
      setCustomSystemPrompt((prev) =>
        prev ? `${prev}\n\n${incomingSkillInstruction}` : incomingSkillInstruction
      )
      setShowAdvancedDirector(true)
      setMsg('已注入管理员思考 Skill 规则到本次创作系统指令')
    }
  }, [incomingSkillInstruction])

  useEffect(() => {
    if (provider === 'simulated_reasoning' && !model.startsWith('zx-')) {
      setModel('zx-director-sim-v4')
    } else if ((provider === 'google_account_gemini4' || provider === 'antigravity_cli') && model.startsWith('zx-')) {
      setModel('gemini-4-neon-medium')
    } else if (provider === 'gemini' && (model.startsWith('zx-') || model.includes('-medium'))) {
      setModel('gemini-2.5-pro')
    } else if (provider === 'deepseek' && (model.startsWith('gemini') || model.startsWith('zx-'))) {
      setModel('deepseek-reasoner')
    }
  }, [provider])

  async function loadProjectLinksAndLocalImages() {
    if (!projectId) return
    const [linksRes, assetsRes] = await Promise.all([
      api(`/api/projects/${projectId}/links`).catch(() => ({ links: [] })),
      api(`/api/projects/${projectId}/assets`).catch(() => null),
    ])
    setLinks(linksRes.links || [])
    const localFiles = assetsRes?.local_files || {}
    const merged = [
      ...(localFiles.cast || []).map((f) => ({ ...f, category: 'cast', asset_name: f.name })),
      ...(localFiles.scenes || []).map((f) => ({ ...f, category: 'scenes', asset_name: f.name })),
      ...(localFiles.props || []).map((f) => ({ ...f, category: 'props', asset_name: f.name })),
    ]
    if (merged.length > 0) {
      setUploadedAssets((prev) => (prev.length > 0 ? prev : merged.slice(0, 24)))
    }
  }

  useEffect(() => {
    setUploadedAssets([])
    setSelectedAssetPaths(new Set())
    loadProjectLinksAndLocalImages()
  }, [projectId])

  async function ensureActiveProjectId() {
    if (projectId) return projectId
    const created = await api('/api/projects', {
      method: 'POST',
      body: JSON.stringify({ name: 'ZX_Quick_Drama_Project' }),
    })
    onRefresh?.()
    return created?.project?.id || created?.id || 'ZX_Quick_Drama_Project'
  }

  async function diagnoseReasoningModel() {
    setProbeBusy(true)
    setProbeResult(null)
    setErr('')
    try {
      const res = await api('/api/llm/diagnose', {
        method: 'POST',
        body: JSON.stringify({
          provider,
          model,
          base_url: customBaseUrl.trim(),
          api_key: customApiKey.trim(),
          run_live_probe: true,
        }),
      }).catch(async () => {
        if (provider === 'simulated_reasoning') {
          return {
            ok: true,
            provider: 'simulated_reasoning',
            resolved_model: model,
            auth_route: 'local_director_simulator',
            latency_ms: 8,
            message: '模拟推理引擎就绪：可离线深度解析剧本、多张资产图与链接文档并输出复查建议。',
          }
        }
        return api('/api/agy/probe', {
          method: 'POST',
          body: JSON.stringify({ model }),
        })
      })
      setProbeResult(res)
      if (res.ok) {
        setMsg(res.message || `连通成功：${res.resolved_model || model}`)
      } else {
        setErr(res.message || '模型连通检测未通过，请查看下方修复提示或切换模拟推理')
      }
    } catch (e) {
      setProbeResult({ ok: false, message: e.message })
      setErr(`模型连通实测失败：${e.message}`)
    } finally {
      setProbeBusy(false)
    }
  }

  async function handleScriptUpload(file) {
    if (!file) return
    setBusyUpload(true)
    setErr('')
    setMsg('')
    try {
      const targetPid = await ensureActiveProjectId()
      const fd = new FormData()
      fd.append('file', file)
      fd.append('auto_parse', 'true')
      let res
      try {
        res = await apiUpload(`/api/projects/${targetPid}/upload/script`, fd)
      } catch {
        const fd2 = new FormData()
        fd2.append('file', file)
        res = await apiUpload('/api/quick-studio/parse-script', fd2)
      }

      if (res?.text) {
        setScriptText(res.text.slice(0, 24000))
      } else if (/\.(md|txt|markdown)$/i.test(file.name)) {
        const txt = await file.text()
        setScriptText(txt.slice(0, 24000))
      } else {
        setScriptText(
          res?.preview ||
            `（已导入剧本文件：${file.name}，共 ${(res?.char_count || 0).toLocaleString()} 字，推理时将自动读取完整解析正文）`
        )
      }
      setMsg(
        `剧本「${file.name}」已成功解析入库（${(res?.char_count || 0).toLocaleString()} 字` +
          (res?.page_count ? ` · ${res.page_count} 页` : '') +
          '）'
      )
      onRefresh?.()
    } catch (e) {
      setErr(`剧本上传解析失败：${e.message}`)
    } finally {
      setBusyUpload(false)
    }
  }

  async function handleMultiImageUpload(fileList) {
    if (!fileList?.length) return
    setBusyUpload(true)
    setErr('')
    setMsg('')
    try {
      const targetPid = await ensureActiveProjectId()
      const uploaded = []
      for (const file of Array.from(fileList)) {
        const fd = new FormData()
        fd.append('file', file)
        fd.append('category', imgCategory)
        const cleanName = file.name.replace(/\.[^.]+$/, '')
        fd.append('asset_name', cleanName)
        const res = await apiUpload(`/api/projects/${targetPid}/upload/asset`, fd)
        uploaded.push({
          filename: res.filename || file.name,
          asset_name: res.asset_name || cleanName,
          path: res.path,
          category: normalizeCategoryKey(res.category || imgCategory),
          width: res.width,
          height: res.height,
          lighting_mood: res.lighting_mood || res.metadata?.lighting_mood || '',
          visual_summary: res.visual_summary || res.metadata?.visual_summary || '',
        })
      }
      setUploadedAssets((prev) => [...uploaded, ...prev])
      setSelectedAssetPaths((prev) => {
        const next = new Set(prev)
        uploaded.forEach((u) => next.add(u.path))
        return next
      })
      setMsg(`成功上传 ${uploaded.length} 张【${CATEGORY_LABELS[imgCategory]}】资产参考图并自动绑定视觉锚点！`)
      onRefresh?.()
    } catch (e) {
      setErr(`资产图上传失败：${e.message}`)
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

  function updateAssetItem(path, patch) {
    setUploadedAssets((prev) => prev.map((a) => (a.path === path ? { ...a, ...patch } : a)))
  }

  function removeAssetFromList(path) {
    setUploadedAssets((prev) => prev.filter((a) => a.path !== path))
    setSelectedAssetPaths((prev) => {
      const next = new Set(prev)
      next.delete(path)
      return next
    })
  }

  async function handleIngestLink(e) {
    e.preventDefault()
    if (!linkUrl.trim()) return
    setBusyLink(true)
    setErr('')
    setMsg('')
    try {
      const targetPid = await ensureActiveProjectId()
      const res = await api(`/api/projects/${targetPid}/links`, {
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
        `参考链接文档「${res.link.title}」已提取挂载（${res.link.char_count} 字` +
          (res.link.warning ? ` · ${res.link.warning}` : '') +
          '）'
      )
    } catch (e2) {
      setErr(`链接文档解析失败：${e2.message}`)
    } finally {
      setBusyLink(false)
    }
  }

  async function removeLink(linkId) {
    if (!projectId) return
    try {
      await api(`/api/projects/${projectId}/links/${linkId}`, { method: 'DELETE' })
      setLinks((prev) => prev.filter((x) => x.id !== linkId))
    } catch (e) {
      setErr(`移除链接失败：${e.message}`)
    }
  }

  function buildCustomApiConfig() {
    if (!customBaseUrl.trim() && !customApiKey.trim()) return null
    return {
      base_url: customBaseUrl.trim(),
      api_key: customApiKey.trim(),
      model,
    }
  }

  async function runQuickGenerate({ repairNow = false } = {}) {
    setStreaming(true)
    setErr('')
    setMsg('')
    setStreamStage(
      provider === 'simulated_reasoning'
        ? '正在启动模拟推理导演引擎...'
        : '正在连接本机 Google / Gemini 4 多模态推理链...'
    )
    setStreamChars(0)
    setStreamElapsed(0)
    if (!repairNow) {
      setPromptOutput('')
      setReasoningTrace('')
      setRunResult(null)
    }

    const chosenAssets = uploadedAssets.filter((a) => selectedAssetPaths.has(a.path))
    const ctrl = new AbortController()
    abortRef.current = ctrl

    try {
      const targetPid = await ensureActiveProjectId()
      const payload = {
        script_text: scriptText.startsWith('（已导入剧本文件') ? '' : scriptText,
        segment_id: segmentId.trim(),
        output_mode: outputMode,
        freedom_level: freedomLevel,
        custom_system_prompt: customSystemPrompt.trim(),
        extra_instructions: repairNow
          ? `${extraInstr}\n\n请重点按上一轮复查建议逐项润色修正：\n${(runResult?.suggestions || [])
              .map((s, i) => `${i + 1}. [${s.severity}] ${s.target}: ${s.issue} -> ${s.suggestion}`)
              .join('\n')}`
          : extraInstr,
        asset_images: chosenAssets,
        include_project_links: true,
        provider_override: provider,
        model_override: model,
        custom_api_config: buildCustomApiConfig(),
        auto_review: autoReview,
        auto_repair: repairNow || autoRepair,
      }

      let finalRes = null
      try {
        finalRes = await streamSse(`/api/projects/${targetPid}/stream/quick-studio/run`, payload, {
          signal: ctrl.signal,
          onEvent: (ev) => {
            if (ev.event === 'status') {
              setStreamStage(ev.message || '正在多模态推理...')
            } else if (ev.event === 'thinking') {
              if (ev.reasoning_trace) setReasoningTrace(ev.reasoning_trace)
              else if (ev.delta) setReasoningTrace((prev) => prev + ev.delta)
            } else if (ev.event === 'delta') {
              setPromptOutput((prev) => prev + (ev.delta || ''))
              setStreamChars(ev.chars || 0)
              setStreamElapsed(ev.elapsed_seconds || 0)
            }
          },
        })
      } catch (sseErr) {
        if (sseErr.name === 'AbortError') throw sseErr
        // Graceful JSON fallback if stream endpoint unavailable
        finalRes = await api(`/api/projects/${targetPid}/quick-studio/run`, {
          method: 'POST',
          body: JSON.stringify(payload),
        })
      }

      if (finalRes) {
        setPromptOutput(finalRes.content || '')
        if (finalRes.reasoning_trace) setReasoningTrace(finalRes.reasoning_trace)
        setRunResult(finalRes)
        setMsg(
          `提示词与复查建议已生成（模型：${finalRes.resolved_model || finalRes.model || model} · 绑定 ${
            finalRes.asset_count ?? chosenAssets.length
          } 张资产图 · ${finalRes.link_count ?? links.length} 份参考文档` +
            (finalRes.review ? ` · 复查得分 ${finalRes.review.total_score}/100` : '') +
            '）'
        )
        onRefresh?.()
      }
    } catch (e) {
      if (e.name === 'AbortError') {
        setMsg('已手动停止流式推理')
      } else {
        setErr(`提示词生成失败：${e.message}`)
      }
    } finally {
      setStreaming(false)
      setStreamStage('')
      abortRef.current = null
    }
  }

  async function applyReviewPolishOneClick() {
    if (!promptOutput.trim()) return
    const suggestions = runResult?.suggestions || []
    if (!suggestions.length) {
      await runQuickGenerate({ repairNow: true })
      return
    }
    setPolishing(true)
    setErr('')
    setMsg('')
    const chosenAssets = uploadedAssets.filter((a) => selectedAssetPaths.has(a.path))
    try {
      const targetPid = await ensureActiveProjectId()
      const res = await api(`/api/projects/${targetPid}/quick-studio/apply-review`, {
        method: 'POST',
        body: JSON.stringify({
          prompt_text: promptOutput,
          suggestions,
          output_mode: outputMode,
          script_text: scriptText.startsWith('（已导入剧本文件') ? '' : scriptText,
          extra_instructions: extraInstr,
          asset_images: chosenAssets,
          provider_override: provider,
          model_override: model,
          custom_api_config: buildCustomApiConfig(),
        }),
      })
      if (res?.content) {
        setPromptOutput(res.content)
        if (res.reasoning_trace) setReasoningTrace(res.reasoning_trace)
        setRunResult((prev) => ({
          ...(prev || {}),
          content: res.content,
          review: res.review || prev?.review,
          suggestions: res.suggestions || [],
          auto_fixes: res.auto_fixes || prev?.auto_fixes,
          resolved_model: res.model || prev?.resolved_model,
        }))
        setMsg(
          `已一键采纳 ${res.applied_count || suggestions.length} 条复查建议完成精修润色` +
            (res.review ? `，最新复查得分 ${res.review.total_score}/100！` : '！')
        )
        onRefresh?.()
      }
    } catch {
      // Fallback to guided repair generation
      await runQuickGenerate({ repairNow: true })
    } finally {
      setPolishing(false)
    }
  }

  async function syncPromptToProjectSegment() {
    if (!promptOutput.trim()) return
    const targetSeg = (segmentId || 'EP01-S01').trim().toUpperCase()
    setSyncingSegment(true)
    setErr('')
    try {
      const targetPid = await ensureActiveProjectId()
      await api(`/api/projects/${targetPid}/segments/${encodeURIComponent(targetSeg)}`, {
        method: 'PUT',
        body: JSON.stringify({ content: promptOutput }),
      })
      setSegmentId(targetSeg)
      setMsg(`已将当前提示词同步归档至剧目分集【${targetSeg}】！`)
      onRefresh?.()
    } catch (e) {
      setErr(`同步写入分集失败：${e.message}`)
    } finally {
      setSyncingSegment(false)
    }
  }

  function copyPrompt() {
    if (!promptOutput) return
    navigator.clipboard
      ?.writeText(promptOutput)
      .then(() => setMsg('已复制完整提示词到剪贴板'))
      .catch(() => {})
  }

  const parsedSections = useMemo(() => parsePromptSections(promptOutput), [promptOutput])
  const selectedAssetsList = useMemo(
    () => uploadedAssets.filter((a) => selectedAssetPaths.has(a.path)),
    [uploadedAssets, selectedAssetPaths]
  )

  return (
    <div className="space-y-4">
      {/* STEP 01: HERO MODEL & FREEDOM WORKBENCH */}
      <div className="zx-gradient-hero rounded-2xl p-4 space-y-3.5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <span className="btn-sapphire rounded-full px-2.5 py-0.5 font-mono text-[10px] font-bold">
                STEP 01 · 推理引擎与自由度
              </span>
              <h2 className="text-sm font-extrabold tracking-tight text-slate-900">
                高自由度多模态导演创作台 · 剧本 + 资产图 + 参考链接 → 自动生成提示词 &amp; 复查建议
              </h2>
            </div>
            <p className="mt-1 text-xs text-slate-600">
              自由切换本机 Google 账号 Gemini 4 推理、离线高拟真【模拟推理】或任意外部大模型 API，直接上传剧本、人物/场景/道具图与飞书/Google文档链接一站式成稿。
            </p>
          </div>
          {!currentUser && (
            <button
              type="button"
              onClick={onOpenAccount}
              className="btn-sapphire flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-semibold"
            >
              <Sparkles className="h-3.5 w-3.5" /> 一键登录 Google / 创建账号
            </button>
          )}
        </div>

        {/* 3 Primary Engine Cards */}
        <div className="grid grid-cols-1 gap-2.5 md:grid-cols-3 text-xs">
          {[
            {
              id: 'google_account_gemini4',
              badge: 'Google 直连',
              title: 'Gemini 4（本机 Google 账号推理）',
              desc: '自动桥接电脑已登录 Google / Antigravity / OAuth 会话',
              activeMatch: provider === 'google_account_gemini4' || provider === 'antigravity_cli',
            },
            {
              id: 'simulated_reasoning',
              badge: '零配置秒出',
              title: '模拟推理（Simulated Director）',
              desc: '真实解析上传剧本、资产图视觉特征与文档，输出完整思维链与复查',
              activeMatch: provider === 'simulated_reasoning',
            },
            {
              id: 'openai_compatible',
              badge: '自定义 API',
              title: '外部大模型 API（Gemini / DeepSeek / Claude）',
              desc: '自由接入任意自定义 Base URL 与 API Key 多模态接口',
              activeMatch: !['google_account_gemini4', 'antigravity_cli', 'simulated_reasoning'].includes(provider),
            },
          ].map((card) => (
            <button
              key={card.id}
              type="button"
              onClick={() => setProvider(card.id)}
              className={`rounded-xl border p-3 text-left transition ${
                card.activeMatch
                  ? 'border-blue-500 bg-white shadow-sm ring-2 ring-blue-500/15'
                  : 'border-slate-200/80 bg-white/70 hover:border-blue-300 hover:bg-white'
              }`}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="font-bold text-slate-900">{card.title}</span>
                <span
                  className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${
                    card.activeMatch ? 'bg-blue-600 text-white' : 'bg-blue-50 text-blue-700'
                  }`}
                >
                  {card.badge}
                </span>
              </div>
              <p className="mt-1 text-[11px] leading-snug text-slate-500">{card.desc}</p>
            </button>
          ))}
        </div>

        {/* Detailed Model + Creation Freedom + Live Connectivity Test */}
        <div className="grid grid-cols-1 gap-2.5 md:grid-cols-12 text-xs">
          {!['google_account_gemini4', 'antigravity_cli', 'simulated_reasoning'].includes(provider) && (
            <div className="md:col-span-2">
              <label className="text-[11px] font-medium text-slate-600">API 协议类型</label>
              <select
                value={provider}
                onChange={(e) => setProvider(e.target.value)}
                className="input-ceramic mt-1 w-full rounded-xl px-2.5 py-2 font-medium"
              >
                <option value="gemini">Google Gemini API</option>
                <option value="openai_compatible">OpenAI 兼容接口</option>
                <option value="deepseek">DeepSeek API</option>
                <option value="claude">Anthropic Claude</option>
              </select>
            </div>
          )}

          <div
            className={
              ['google_account_gemini4', 'antigravity_cli', 'simulated_reasoning'].includes(provider)
                ? 'md:col-span-4'
                : 'md:col-span-3'
            }
          >
            <label className="text-[11px] font-medium text-slate-600">
              当前推理模型
              {agyStatus?.gemini_weekly_remaining &&
                (provider === 'google_account_gemini4' || provider === 'antigravity_cli') && (
                  <span className="ml-1.5 rounded bg-emerald-100 px-1.5 py-0.5 font-mono text-[10px] font-bold text-emerald-700">
                    余量 {agyStatus.gemini_weekly_remaining}
                  </span>
                )}
            </label>
            {availableModels.length > 0 ? (
              <select
                value={model}
                onChange={(e) => setModel(e.target.value)}
                className="input-ceramic mt-1 w-full rounded-xl px-2.5 py-2 font-mono text-blue-700"
              >
                {availableModels.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.label || m.id}
                  </option>
                ))}
              </select>
            ) : (
              <input
                value={model}
                onChange={(e) => setModel(e.target.value)}
                placeholder="如 gpt-4o / deepseek-reasoner / claude-3-7-sonnet"
                className="input-ceramic mt-1 w-full rounded-xl px-2.5 py-2 font-mono"
              />
            )}
          </div>

          <div className="md:col-span-3">
            <label className="text-[11px] font-medium text-slate-600">提示词创作模式（高自由度切换）</label>
            <select
              value={outputMode}
              onChange={(e) => setOutputMode(e.target.value)}
              className="input-ceramic mt-1 w-full rounded-xl px-2.5 py-2 font-semibold text-slate-800"
            >
              <option value="high_freedom">高自由度创意模式（不锁死栏位 · 复杂长镜）</option>
              <option value="v46_seven_col">V4.6 标准七栏导演提示词（30s 严检）</option>
              <option value="ten_column">十栏精细制片工作台（全要素拆解）</option>
            </select>
          </div>

          <div className="md:col-span-3">
            <div className="flex items-center justify-between text-[11px] font-medium text-slate-600">
              <span>创作自由度张力</span>
              <span className="font-mono font-bold text-blue-700">{Math.round(freedomLevel * 100)}%</span>
            </div>
            <input
              type="range"
              min="0.2"
              max="1.0"
              step="0.05"
              value={freedomLevel}
              onChange={(e) => setFreedomLevel(Number(e.target.value))}
              className="mt-2.5 w-full accent-blue-600"
            />
          </div>

          <div className="flex items-end md:col-span-2">
            <button
              type="button"
              disabled={probeBusy}
              onClick={diagnoseReasoningModel}
              className="btn-ceramic flex w-full items-center justify-center gap-1.5 rounded-xl px-3 py-2 text-xs font-semibold text-blue-700"
              title="检测当前选择的推理模型与账号连通状态"
            >
              {probeBusy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Cpu className="h-3.5 w-3.5" />}
              测试推理连通性
            </button>
          </div>
        </div>

        {/* Custom API inline inputs when external LLM selected */}
        {!['google_account_gemini4', 'antigravity_cli', 'simulated_reasoning'].includes(provider) && (
          <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 text-xs">
            <input
              value={customBaseUrl}
              onChange={(e) => setCustomBaseUrl(e.target.value)}
              placeholder="可选：自定义 API Base URL（如 https://api.deepseek.com/v1）"
              className="input-ceramic rounded-xl px-3 py-2 font-mono text-[11px]"
            />
            <input
              type="password"
              value={customApiKey}
              onChange={(e) => setCustomApiKey(e.target.value)}
              placeholder="可选：填入本次直连 API Key（留空则读取系统已保存密钥）"
              className="input-ceramic rounded-xl px-3 py-2 font-mono text-[11px]"
            />
          </div>
        )}

        {/* Custom System / Director Prompt Toggle */}
        <div>
          <button
            type="button"
            onClick={() => setShowAdvancedDirector((v) => !v)}
            className="flex items-center gap-1 text-[11px] font-semibold text-blue-700 hover:underline"
          >
            <Sliders className="h-3 w-3" />
            {showAdvancedDirector ? '收起自定义导演系统规则' : '+ 自定义导演系统提示词 / 风格约束（高自由度定制）'}
          </button>
          {showAdvancedDirector && (
            <textarea
              rows={2}
              value={customSystemPrompt}
              onChange={(e) => setCustomSystemPrompt(e.target.value)}
              placeholder="在此输入您专属的导演规则、镜头语言偏好或目标视频模型（如 Seedance / Kling / Higgsfield）语法要求..."
              className="input-ceramic mt-2 w-full rounded-xl p-2.5 text-xs"
            />
          )}
        </div>

        {/* Live Diagnostic Result Banner */}
        {probeResult && (
          <div
            className={`rounded-xl border px-3.5 py-2.5 text-xs space-y-1 ${
              probeResult.ok
                ? 'border-emerald-200 bg-emerald-50/95 text-emerald-900'
                : 'border-amber-200 bg-amber-50/95 text-amber-900'
            }`}
          >
            <div className="flex flex-wrap items-center justify-between gap-2 font-semibold">
              <span>
                {probeResult.ok ? '✓ 推理链路畅通：' : '⚠ 推理检测提示：'}
                {probeResult.message}
              </span>
              <span className="font-mono text-[11px]">
                {probeResult.resolved_model ? `模型: ${probeResult.resolved_model}` : ''}
                {probeResult.auth_route ? ` · 通道: ${probeResult.auth_route}` : ''}
                {probeResult.latency_ms !== undefined ? ` · ${probeResult.latency_ms}ms` : ''}
              </span>
            </div>
            {probeResult.fix_hints?.length > 0 && (
              <div className="text-[11px] opacity-90">修复建议：{probeResult.fix_hints.join('；')}</div>
            )}
          </div>
        )}
      </div>

      {msg && (
        <div className="rounded-xl border border-blue-200 bg-blue-50/95 px-4 py-2.5 text-xs font-medium text-blue-900">
          {msg}
        </div>
      )}
      {err && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs font-medium text-rose-800">
          {err}
        </div>
      )}

      {/* MAIN WORKBENCH: STEP 02 (LEFT) + STEP 03 (RIGHT) */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        {/* STEP 02: MULTIMODAL INPUTS (5 cols) */}
        <div className="space-y-3.5 lg:col-span-5">
          {/* 2A. Script Upload / Drag & Drop / Paste */}
          <div
            onDragOver={(e) => {
              e.preventDefault()
              setScriptDragOver(true)
            }}
            onDragLeave={() => setScriptDragOver(false)}
            onDrop={(e) => {
              e.preventDefault()
              setScriptDragOver(false)
              const f = e.dataTransfer?.files?.[0]
              if (f) handleScriptUpload(f)
            }}
            className={`studio-panel rounded-2xl p-4 space-y-2.5 text-xs transition ${
              scriptDragOver ? 'ring-2 ring-blue-500 border-blue-500' : ''
            }`}
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="flex items-center gap-1.5 font-bold text-slate-900">
                <FileText className="h-4 w-4 text-blue-600" />
                STEP 02-A · 上传或粘贴剧本
              </span>
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => setScriptText(SAMPLE_SCRIPT_SNIPPET)}
                  className="btn-ceramic rounded-lg px-2 py-1 text-[11px] font-medium text-slate-600"
                >
                  填入示例剧本
                </button>
                <input
                  ref={scriptInputRef}
                  type="file"
                  accept=".md,.txt,.docx,.pdf,.markdown"
                  className="hidden"
                  onChange={(e) => handleScriptUpload(e.target.files?.[0])}
                />
                <button
                  type="button"
                  disabled={busyUpload}
                  onClick={() => scriptInputRef.current?.click()}
                  className="btn-sapphire flex items-center gap-1 rounded-lg px-2.5 py-1 text-[11px] font-semibold"
                >
                  <Upload className="h-3 w-3" /> 上传剧本 (.txt/.md/.docx/.pdf)
                </button>
              </div>
            </div>

            <textarea
              rows={6}
              value={scriptText}
              onChange={(e) => setScriptText(e.target.value)}
              placeholder={
                projectDetail?.project?.script_path
                  ? '已关联当前剧目原剧本（留空将自动读取原剧本），也可直接拖拽剧本文件到此处，或粘贴本场剧情与对白...'
                  : '支持拖拽 .txt / .md / .docx / .pdf 剧本文件到此框，或直接粘贴分场剧本、人物小传与复杂导演需求...'
              }
              className="input-ceramic w-full rounded-xl p-2.5 text-xs leading-relaxed"
            />
            <div className="flex items-center justify-between text-[11px] text-slate-400">
              <span>支持 Word / PDF / Markdown 原剧本解析</span>
              <span className="font-mono">{scriptText.length} 字</span>
            </div>
          </div>

          {/* 2B. Multi-Image Asset Upload (Character / Scene / Prop) */}
          <div
            onDragOver={(e) => {
              e.preventDefault()
              setImgDragOver(true)
            }}
            onDragLeave={() => setImgDragOver(false)}
            onDrop={(e) => {
              e.preventDefault()
              setImgDragOver(false)
              if (e.dataTransfer?.files?.length) {
                handleMultiImageUpload(e.dataTransfer.files)
              }
            }}
            className={`studio-panel rounded-2xl p-4 space-y-2.5 text-xs transition ${
              imgDragOver ? 'ring-2 ring-blue-500 border-blue-500' : ''
            }`}
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="flex items-center gap-1.5 font-bold text-slate-900">
                <ImageIcon className="h-4 w-4 text-blue-600" />
                STEP 02-B · 上传对应资产图（多图视觉绑定）
              </span>
              <div className="flex items-center gap-1.5">
                <select
                  value={imgCategory}
                  onChange={(e) => setImgCategory(e.target.value)}
                  className="input-ceramic rounded-lg px-2 py-1 text-[11px] font-medium"
                  aria-label="资产图默认分类"
                >
                  <option value="cast">人物人设图</option>
                  <option value="scenes">场景空镜图</option>
                  <option value="props">核心道具图</option>
                </select>
                <input
                  ref={imgInputRef}
                  type="file"
                  accept="image/*"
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
                  <Upload className="h-3 w-3" /> 多选上传资产图
                </button>
              </div>
            </div>

            {uploadedAssets.length > 0 ? (
              <div className="grid max-h-56 grid-cols-2 gap-2 overflow-y-auto pr-0.5 sm:grid-cols-3">
                {uploadedAssets.map((a) => {
                  const picked = selectedAssetPaths.has(a.path)
                  const catKey = normalizeCategoryKey(a.category)
                  return (
                    <div
                      key={a.path}
                      className={`overflow-hidden rounded-xl border bg-white transition ${
                        picked ? 'border-blue-600 ring-2 ring-blue-500/20' : 'border-slate-200 opacity-75 hover:opacity-100'
                      }`}
                    >
                      <div className="relative">
                        <button
                          type="button"
                          onClick={() => toggleAssetSelection(a.path)}
                          className="block w-full text-left"
                        >
                          <img
                            src={imageUrl(a.path)}
                            alt={a.asset_name || a.filename}
                            className="h-20 w-full object-cover"
                          />
                        </button>
                        <button
                          type="button"
                          onClick={() => toggleAssetSelection(a.path)}
                          className={`absolute left-1.5 top-1.5 rounded-full px-1.5 py-0.5 text-[9px] font-bold shadow ${
                            picked ? 'bg-blue-600 text-white' : 'bg-white/90 text-slate-600'
                          }`}
                        >
                          {picked ? '✓ 已绑定' : '点击绑定'}
                        </button>
                        <button
                          type="button"
                          onClick={() => removeAssetFromList(a.path)}
                          className="absolute right-1 top-1 rounded-full bg-slate-900/55 p-1 text-white hover:bg-rose-600"
                          title="从列表移除"
                        >
                          <Trash2 className="h-2.5 w-2.5" />
                        </button>
                      </div>
                      <div className="space-y-1 p-1.5">
                        <input
                          value={a.asset_name || ''}
                          onChange={(e) => updateAssetItem(a.path, { asset_name: e.target.value })}
                          placeholder="资产锚点名"
                          className="w-full truncate rounded border border-slate-200/80 px-1.5 py-0.5 text-[10px] font-semibold text-slate-800"
                        />
                        <div className="flex items-center justify-between gap-1">
                          <select
                            value={catKey}
                            onChange={(e) => updateAssetItem(a.path, { category: e.target.value })}
                            className="rounded bg-blue-50 px-1 py-0.5 text-[9px] font-bold text-blue-700"
                          >
                            <option value="cast">人物</option>
                            <option value="scenes">场景</option>
                            <option value="props">道具</option>
                          </select>
                          {a.width && a.height && (
                            <span className="font-mono text-[9px] text-slate-400">
                              {a.width}×{a.height}
                            </span>
                          )}
                        </div>
                      </div>
                    </div>
                  )
                })}
              </div>
            ) : (
              <div
                onClick={() => imgInputRef.current?.click()}
                className="surface-recessed cursor-pointer rounded-xl py-5 text-center text-[11px] text-slate-500 hover:border-blue-400"
              >
                拖拽或点击上传多张【人物 / 场景 / 道具】资产参考图（模型将自动提取视觉特征并锚定一致性）
              </div>
            )}
          </div>

          {/* 2C. Reference Link Documents (Feishu / Google Docs / GitHub / Web) */}
          <div className="studio-panel rounded-2xl p-4 space-y-2.5 text-xs">
            <div className="flex items-center justify-between">
              <span className="flex items-center gap-1.5 font-bold text-slate-900">
                <Link2 className="h-4 w-4 text-blue-600" />
                STEP 02-C · 挂载参考链接文档（处理高复杂度项目）
              </span>
              <button
                type="button"
                onClick={() => setShowManualLinkBox((v) => !v)}
                className="text-[11px] font-medium text-blue-600 hover:underline"
              >
                {showManualLinkBox ? '收起摘要框' : '+ 附带手动文本'}
              </button>
            </div>

            <form onSubmit={handleIngestLink} className="space-y-2">
              <div className="flex gap-1.5">
                <input
                  type="url"
                  required
                  value={linkUrl}
                  onChange={(e) => setLinkUrl(e.target.value)}
                  placeholder="粘贴飞书文档 / Google Docs / GitHub / 设定资料 URL..."
                  className="input-ceramic flex-1 rounded-lg px-2.5 py-1.5 text-xs"
                />
                <button
                  type="submit"
                  disabled={busyLink}
                  className="btn-ceramic flex items-center gap-1 rounded-lg px-3 py-1.5 text-xs font-semibold text-blue-700"
                >
                  {busyLink ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Globe className="h-3.5 w-3.5" />}
                  解析挂载
                </button>
              </div>
              <input
                value={linkLabel}
                onChange={(e) => setLinkLabel(e.target.value)}
                placeholder="可选备注标题（例如：全剧人物服装与美术世界观总表）"
                className="input-ceramic w-full rounded-lg px-2.5 py-1.5 text-[11px]"
              />
              {showManualLinkBox && (
                <textarea
                  rows={2}
                  value={linkManualText}
                  onChange={(e) => setLinkManualText(e.target.value)}
                  placeholder="若私密内网链接需额外补充说明，可在此粘贴核心设定摘录..."
                  className="input-ceramic w-full rounded-lg p-2 text-[11px]"
                />
              )}
            </form>

            {links.length > 0 && (
              <div className="max-h-36 space-y-1.5 overflow-y-auto">
                {links.map((lk) => (
                  <div
                    key={lk.id}
                    className="surface-recessed flex items-center justify-between gap-2 rounded-lg px-2.5 py-1.5"
                  >
                    <div className="min-w-0">
                      <div className="truncate font-semibold text-slate-800">{lk.title}</div>
                      <div className="truncate font-mono text-[10px] text-slate-500">
                        {lk.char_count}字 · {lk.source_mode || lk.source_method || 'web'} · {lk.url}
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() => removeLink(lk.id)}
                      className="text-slate-400 hover:text-rose-600"
                      title="移除参考链接"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* 2D. Director Extra Instructions & Primary Trigger */}
          <div className="studio-panel rounded-2xl p-4 space-y-3 text-xs">
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="text-[11px] font-medium text-slate-600">关联剧目集段号</label>
                <input
                  value={segmentId}
                  onChange={(e) => setSegmentId(e.target.value.toUpperCase())}
                  placeholder="EP01-S01"
                  className="input-ceramic mt-1 w-full rounded-lg px-2.5 py-1.5 font-mono text-xs font-semibold text-blue-700"
                />
              </div>
              <div className="flex flex-col justify-end gap-1 pb-0.5">
                <label className="flex items-center gap-1.5 text-[11px] font-medium text-slate-700">
                  <input
                    type="checkbox"
                    checked={autoReview}
                    onChange={(e) => setAutoReview(e.target.checked)}
                  />
                  同步生成 A05 复查建议
                </label>
                <label className="flex items-center gap-1.5 text-[11px] font-medium text-slate-700">
                  <input
                    type="checkbox"
                    checked={autoRepair}
                    onChange={(e) => setAutoRepair(e.target.checked)}
                  />
                  低于 95 分自动返修一轮
                </label>
              </div>
            </div>

            <textarea
              rows={2}
              value={extraInstr}
              onChange={(e) => setExtraInstr(e.target.value)}
              placeholder="本场补充导演调度指令（例如：开场前3秒强视觉钩子、手持推镜特写眼神、适配 Higgsfield 9:16 竖屏运镜...）"
              className="input-ceramic w-full rounded-xl p-2.5 text-xs"
            />

            <div className="flex gap-2">
              {!streaming ? (
                <button
                  type="button"
                  onClick={() => runQuickGenerate({ repairNow: false })}
                  className="btn-sapphire flex flex-1 items-center justify-center gap-2 rounded-xl py-3 text-xs font-bold tracking-wide"
                >
                  <Play className="h-4 w-4" /> 自动生成提示词 + 复查建议
                </button>
              ) : (
                <button
                  type="button"
                  onClick={() => abortRef.current?.abort()}
                  className="flex flex-1 items-center justify-center gap-2 rounded-xl bg-rose-600 py-3 text-xs font-bold text-white"
                >
                  <Square className="h-3.5 w-3.5" /> 停止推理 ({streamChars}字 · {streamElapsed}s)
                </button>
              )}
            </div>
          </div>
        </div>

        {/* STEP 03: GENERATED PROMPTS, REASONING TRACE & POST-REVIEW SUGGESTIONS (7 cols) */}
        <div className="space-y-4 lg:col-span-7">
          {/* Collapsible Director Reasoning Chain */}
          {(reasoningTrace || streaming) && (
            <div className="studio-panel rounded-2xl p-3.5 space-y-2 text-xs">
              <button
                type="button"
                onClick={() => setShowReasoning((v) => !v)}
                className="flex w-full items-center justify-between text-left"
              >
                <span className="flex items-center gap-2 font-bold text-slate-800">
                  <BrainCircuit className="h-4 w-4 text-blue-600" />
                  <span>导演模型推理思考链 (Chain-of-Thought)</span>
                  {runResult?.auth_route && (
                    <span className="rounded bg-blue-50 px-2 py-0.5 font-mono text-[10px] font-semibold text-blue-700">
                      {runResult.resolved_model || runResult.model} · {runResult.auth_route}
                    </span>
                  )}
                </span>
                {showReasoning ? (
                  <ChevronDown className="h-4 w-4 text-slate-400" />
                ) : (
                  <ChevronRight className="h-4 w-4 text-slate-400" />
                )}
              </button>
              {showReasoning && (
                <pre className="surface-recessed max-h-40 overflow-y-auto whitespace-pre-wrap rounded-xl p-3 font-mono text-[11px] leading-relaxed text-slate-600">
                  {reasoningTrace || streamStage || '正在构建多模态场面调度与镜头逻辑...'}
                </pre>
              )}
            </div>
          )}

          {/* Live Prompt Editor & Structured Cards */}
          <div className="studio-panel rounded-2xl p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200/60 pb-2.5">
              <div className="flex flex-wrap items-center gap-2">
                <Zap className={`h-4 w-4 text-blue-600 ${streaming ? 'animate-pulse' : ''}`} />
                <span className="text-sm font-bold text-slate-900">STEP 03 · 自动生成的提示词成果</span>
                {streaming && (
                  <span className="rounded-full bg-blue-50 px-2.5 py-0.5 font-mono text-[10px] font-semibold text-blue-700">
                    {streamStage} · {streamChars}字 · {streamElapsed}s
                  </span>
                )}
                <div className="flex items-center rounded-lg border border-slate-200/80 bg-slate-50/80 p-0.5 text-[11px]">
                  <button
                    type="button"
                    onClick={() => setPromptViewMode('editor')}
                    className={`flex items-center gap-1 rounded-md px-2 py-0.5 font-medium ${
                      promptViewMode === 'editor' ? 'bg-white text-blue-700 shadow-2xs' : 'text-slate-500'
                    }`}
                  >
                    <AlignLeft className="h-3 w-3" /> 编辑全文
                  </button>
                  <button
                    type="button"
                    onClick={() => setPromptViewMode('cards')}
                    className={`flex items-center gap-1 rounded-md px-2 py-0.5 font-medium ${
                      promptViewMode === 'cards' ? 'bg-white text-blue-700 shadow-2xs' : 'text-slate-500'
                    }`}
                  >
                    <LayoutList className="h-3 w-3" /> 分栏卡片 ({parsedSections.length})
                  </button>
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-1.5">
                <button
                  type="button"
                  disabled={!promptOutput}
                  onClick={copyPrompt}
                  className="btn-ceramic flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-[11px] font-medium disabled:opacity-40"
                >
                  <Copy className="h-3 w-3" /> 复制
                </button>
                <button
                  type="button"
                  disabled={!promptOutput || syncingSegment}
                  onClick={syncPromptToProjectSegment}
                  className="btn-ceramic flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-[11px] font-semibold text-blue-700 disabled:opacity-40"
                >
                  {syncingSegment ? <Loader2 className="h-3 w-3 animate-spin" /> : <Save className="h-3 w-3" />}
                  同步到剧目分集
                </button>
                <button
                  type="button"
                  disabled={!promptOutput}
                  onClick={() => onSendToAutomation?.(promptOutput, selectedAssetsList)}
                  className="btn-sapphire flex items-center gap-1 rounded-lg px-3 py-1.5 text-[11px] font-semibold disabled:opacity-40"
                >
                  <Send className="h-3 w-3" /> 推送到下游平台自动化
                </button>
              </div>
            </div>

            {promptViewMode === 'editor' || parsedSections.length === 0 ? (
              <textarea
                rows={16}
                value={promptOutput}
                onChange={(e) => setPromptOutput(e.target.value)}
                placeholder="点击左侧「自动生成提示词 + 复查建议」，系统将结合上传剧本、人物/场景/道具资产图与参考链接文档，在此输出可直接用于视频生成的提示词，支持随时自由编辑..."
                className="input-ceramic w-full rounded-xl p-3.5 font-mono text-xs leading-relaxed text-slate-800"
              />
            ) : (
              <div className="max-h-[420px] space-y-2.5 overflow-y-auto pr-1">
                {parsedSections.map((sec, idx) => (
                  <div key={idx} className="studio-card rounded-xl p-3 space-y-1 text-xs">
                    <div className="font-bold text-blue-800">【{sec.title}】</div>
                    <div className="whitespace-pre-wrap font-mono text-[11px] leading-relaxed text-slate-700">
                      {sec.body}
                    </div>
                  </div>
                ))}
              </div>
            )}

            {runResult?.auto_fixes?.length > 0 && (
              <div className="rounded-xl border border-emerald-200 bg-emerald-50/80 px-3 py-2 text-[11px] text-emerald-800">
                <strong>0-Token 规则预检已自动对齐：</strong> {runResult.auto_fixes.join(' · ')}
              </div>
            )}
          </div>

          {/* Post-Review Suggestions & One-Click Polish Card */}
          <div className="studio-panel rounded-2xl p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                {runResult?.review?.passed ? (
                  <CheckCircle2 className="h-4 w-4 text-emerald-600" />
                ) : (
                  <AlertTriangle className="h-4 w-4 text-amber-600" />
                )}
                <h3 className="text-sm font-bold text-slate-900">A05 自动复查诊断与修改建议</h3>
                {runResult?.review && (
                  <span
                    className={`rounded-full px-2.5 py-0.5 font-mono text-xs font-bold ${
                      runResult.review.passed
                        ? 'bg-emerald-100 text-emerald-800'
                        : 'bg-amber-100 text-amber-800'
                    }`}
                  >
                    {runResult.review.total_score} / 100 · {runResult.review.passed ? '高分过审' : '可润色提升'}
                  </span>
                )}
              </div>

              {(runResult?.suggestions?.length > 0 || promptOutput.trim()) && (
                <button
                  type="button"
                  disabled={streaming || polishing || !promptOutput.trim()}
                  onClick={applyReviewPolishOneClick}
                  className="btn-sapphire flex items-center gap-1.5 rounded-xl px-3.5 py-1.5 text-xs font-bold disabled:opacity-45"
                >
                  {polishing ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Wrench className="h-3.5 w-3.5" />}
                  一键采纳复查建议润色
                </button>
              )}
            </div>

            {runResult?.review ? (
              <div className="space-y-3 text-xs">
                <div className="surface-recessed rounded-xl p-3 leading-relaxed text-slate-700">
                  {runResult.review.summary || '已完成空间轴线、资产视觉锚点、对白口型与 R01–R24 连续性复查。'}
                </div>

                {runResult.review.strengths?.length > 0 && (
                  <div className="flex flex-wrap gap-1.5">
                    {runResult.review.strengths.map((st, idx) => (
                      <span
                        key={idx}
                        className="rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-0.5 text-[11px] font-medium text-emerald-700"
                      >
                        ✓ {st}
                      </span>
                    ))}
                  </div>
                )}

                {runResult.suggestions?.length > 0 ? (
                  <div className="space-y-2">
                    <div className="text-[11px] font-semibold text-slate-600">
                      逐镜复查建议清单（共 {runResult.suggestions.length} 项，点击右上角按钮可一键采纳润色）：
                    </div>
                    {runResult.suggestions.map((sg, idx) => (
                      <div key={idx} className="studio-card rounded-xl p-3 space-y-1">
                        <div className="flex items-center gap-2">
                          <span
                            className={`rounded px-1.5 py-0.5 font-mono text-[10px] font-bold ${
                              sg.severity === 'P0'
                                ? 'bg-rose-100 text-rose-700'
                                : sg.severity === 'P1'
                                ? 'bg-amber-100 text-amber-800'
                                : 'bg-blue-100 text-blue-700'
                            }`}
                          >
                            {sg.severity || '优化'}
                          </span>
                          <span className="font-bold text-slate-900">{sg.target || '镜头细节'}</span>
                        </div>
                        <div className="text-slate-700">诊断：{sg.issue}</div>
                        <div className="font-medium text-blue-700">改法：{sg.suggestion}</div>
                      </div>
                    ))}
                  </div>
                ) : (
                  <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-3.5 py-2.5 font-medium text-emerald-800">
                    零阻断问题！当前提示词已满足镜头连贯性与资产一致性，可直接推送至小冰 / Higgsfield / Liblib 执行。
                  </div>
                )}
              </div>
            ) : (
              <div className="surface-recessed rounded-xl py-6 text-center text-xs text-slate-500">
                生成提示词后，此处将自动输出独立 A05 质量评分、R01–R24 风险核查与逐镜修改建议，支持一键采纳润色。
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
