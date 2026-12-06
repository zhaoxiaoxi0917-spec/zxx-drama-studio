import React, { useEffect, useRef, useState } from 'react'
import {
  CheckCircle2,
  XCircle,
  ExternalLink,
  RefreshCw,
  Save,
  Package,
  Clock,
  Wand2,
  ShieldCheck,
  Loader2,
  Copy,
  FolderOpen,
  Zap,
  Square,
  ChevronDown,
  ChevronUp,
  Plus,
  Download,
  FileDown,
  Sparkles,
  Wrench,
  Volume2,
} from 'lucide-react'
import { api, exportDownloadUrl, streamSse, triggerBrowserDownload } from '../api'
import TableReadPanel from './TableReadPanel'

const STAGE_STYLE = {
  queued: { label: '排队中', cls: 'border-slate-200 bg-slate-50 text-slate-600' },
  blocked_missing_asset: { label: '缺图隔离', cls: 'border-amber-300 bg-amber-50 text-amber-800' },
  writing: { label: '流式写稿中', cls: 'border-blue-300 bg-blue-50 text-blue-700 animate-pulse' },
  validating: { label: '硬检中', cls: 'border-sky-300 bg-sky-50 text-sky-700' },
  reviewing: { label: 'A05审查中', cls: 'border-indigo-300 bg-indigo-50 text-indigo-700 animate-pulse' },
  compiling: { label: '编译JSON', cls: 'border-violet-300 bg-violet-50 text-violet-700' },
  draft_ready: { label: '就绪·可填草稿', cls: 'border-emerald-300 bg-emerald-50 text-emerald-700' },
  completed: { label: '已完成', cls: 'border-emerald-300 bg-emerald-50 text-emerald-700' },
  review_failed: { label: '审查退回', cls: 'border-rose-300 bg-rose-50 text-rose-700' },
  failed: { label: '执行失败', cls: 'border-rose-300 bg-rose-50 text-rose-700' },
  cancelled: { label: '已停止', cls: 'border-slate-200 bg-slate-100 text-slate-500' },
}

export default function PromptsTab({
  projectId,
  project,
  segments,
  plannedSegments = [],
  activeSegmentId,
  onSelectSegment,
  lastFileEvent,
  livePipeline,
  onRefresh,
}) {
  const [selectedId, setSelectedId] = useState(
    activeSegmentId || segments?.[0]?.segment_id || plannedSegments?.[0]?.segment_id || 'EP01-S01'
  )
  const [detail, setDetail] = useState(null)
  const [notWrittenYet, setNotWrittenYet] = useState(false)
  const [editMode, setEditMode] = useState(false)
  const [draftText, setDraftText] = useState('')
  const [extraInstr, setExtraInstr] = useState('')
  const [packet, setPacket] = useState(null)
  const [liveReview, setLiveReview] = useState(null)
  const [viewTab, setViewTab] = useState('shots')
  const [contentRevision, setContentRevision] = useState(0)
  const [msg, setMsg] = useState('')
  const [errMsg, setErrMsg] = useState('')
  const [busy, setBusy] = useState(false)
  const [aiAction, setAiAction] = useState('')

  // Real-time streaming state
  const [streaming, setStreaming] = useState(false)
  const [streamText, setStreamText] = useState('')
  const [streamMeta, setStreamMeta] = useState(null)
  const abortRef = useRef(null)

  const [pipelineState, setPipelineState] = useState(livePipeline || null)
  const [showLogs, setShowLogs] = useState(false)
  const [pipelineMode, setPipelineMode] = useState('parallel_fast')
  const [concurrency, setConcurrency] = useState(3)
  const [skipExisting, setSkipExisting] = useState(true)
  const [newSegId, setNewSegId] = useState('')

  useEffect(() => {
    if (livePipeline) setPipelineState(livePipeline)
  }, [livePipeline])

  useEffect(() => {
    if (!projectId) return
    api(`/api/projects/${projectId}/pipeline/status`).then(setPipelineState).catch(() => {})
  }, [projectId])

  useEffect(() => {
    if (activeSegmentId && activeSegmentId.toUpperCase() !== selectedId.toUpperCase()) {
      loadSegment(activeSegmentId)
    }
  }, [activeSegmentId])

  async function loadSegment(segId, { preserveReview = false } = {}) {
    const norm = (segId || '').trim().toUpperCase()
    if (!projectId || !norm) return
    setSelectedId(norm)
    onSelectSegment?.(norm)
    setErrMsg('')
    if (!preserveReview) setLiveReview(null)
    try {
      const res = await api(`/api/projects/${projectId}/segments/${norm}`)
      setDetail(res)
      setDraftText(res.content)
      setNotWrittenYet(false)
      setPacket(null)
    } catch (err) {
      if (err.status === 404) {
        setDetail(null)
        setDraftText('')
        setNotWrittenYet(true)
      } else {
        setErrMsg(err.message)
      }
    }
  }

  useEffect(() => {
    const initial = activeSegmentId || segments?.[0]?.segment_id || plannedSegments?.[0]?.segment_id || 'EP01-S01'
    if (initial) loadSegment(initial)
  }, [projectId])

  useEffect(() => {
    if (lastFileEvent && selectedId && lastFileEvent.filename?.toUpperCase().includes(selectedId.toUpperCase())) {
      loadSegment(selectedId, { preserveReview: true })
      setMsg(`检测到本地文件保存 (${lastFileEvent.filename})，已自动同步并重跑 0-Token 硬检`)
    }
  }, [lastFileEvent])

  async function openInIde(line = 1) {
    if (!detail?.segment?.path) return
    try {
      const res = await api('/api/open-in-ide', {
        method: 'POST',
        body: JSON.stringify({ path: detail.segment.path, line }),
      })
      setMsg(`已在 Antigravity IDE 打开 ${detail.segment.filename} 第 ${line} 行 (${res.via})；保存后自动同步`)
    } catch (err) {
      setErrMsg(`打开 IDE 失败：${err.message}`)
    }
  }

  async function openInFinder() {
    if (!detail?.segment?.path) return
    try {
      await api('/api/open-in-finder', {
        method: 'POST',
        body: JSON.stringify({ path: detail.segment.path }),
      })
      setMsg(`已在 Finder 定位：${detail.segment.path}`)
    } catch (err) {
      setErrMsg(`Finder 打开失败：${err.message}`)
    }
  }

  function copyFullPrompt() {
    const txt = detail?.content || streamText
    if (!txt) return
    navigator.clipboard?.writeText(txt)
      .then(() => setMsg(`已复制 ${selectedId} 完整七栏 TXT（${txt.length} 字）到剪贴板`))
      .catch(() => setErrMsg('复制失败，请手动全选复制'))
  }

  async function saveEdits() {
    setBusy(true)
    setErrMsg('')
    try {
      const res = await api(`/api/projects/${projectId}/segments/${selectedId}`, {
        method: 'PUT',
        body: JSON.stringify({ content: draftText }),
      })
      setDetail((prev) => ({
        ...prev,
        content: draftText,
        validation: res.validation,
        ...(res.gate2_status ? { gate2_status: res.gate2_status } : {}),
      }))
      setEditMode(false)
      setContentRevision((v) => v + 1)
      setMsg('已保存并完成 0-Token 硬检（若修改了正文，请点击 A05 审查刷新放行凭据）')
    } catch (err) {
      setErrMsg(`保存失败：${err.message}`)
    } finally {
      setBusy(false)
    }
  }

  async function runAutoSanitize() {
    if (!projectId || !selectedId) return
    setBusy(true)
    setErrMsg('')
    try {
      const res = await api(`/api/projects/${projectId}/segments/${selectedId}/sanitize`, {
        method: 'POST',
      })
      setDetail((prev) => ({
        ...prev,
        content: res.content,
        validation: res.validation,
        gate2_status: res.gate2_status,
      }))
      setDraftText(res.content)
      setContentRevision((v) => v + 1)
      setMsg(
        res.fixes?.length
          ? `0-Token 自动修整完成（${res.fixes.join('；')}），硬检：${res.validation?.passed ? '通过' : '仍有待修项'}`
          : `当前文本格式规范，无需修整（硬检：${res.validation?.passed ? '通过' : '存在待修项'}）`
      )
    } catch (err) {
      setErrMsg(`修整失败：${err.message}`)
    } finally {
      setBusy(false)
    }
  }

  async function buildCleanPacket() {
    setBusy(true)
    setErrMsg('')
    try {
      const res = await api(`/api/projects/${projectId}/packets/${selectedId}`)
      setPacket(res.packet)
      setViewTab('packet')
    } catch (err) {
      setErrMsg(err.message)
    } finally {
      setBusy(false)
    }
  }

  async function runStreamGenerate(targetSegId = selectedId, customInstructions = extraInstr) {
    const sid = (targetSegId || '').trim().toUpperCase()
    if (!projectId || !sid) return
    setSelectedId(sid)
    onSelectSegment?.(sid)
    setBusy(true)
    setStreaming(true)
    setAiAction('generate')
    setErrMsg('')
    setMsg('')
    setStreamText('')
    setStreamMeta({ stage: 'starting', chars: 0, elapsed: 0, message: `正在启动 ${sid} 实时流式写稿...` })

    const ctrl = new AbortController()
    abortRef.current = ctrl
    try {
      const res = await streamSse(
        `/api/projects/${projectId}/stream/segments/${sid}/generate`,
        { extra_instructions: customInstructions || '' },
        {
          signal: ctrl.signal,
          onEvent: (ev) => {
            if (ev.event === 'status') {
              setStreamMeta((prev) => ({ ...prev, stage: ev.stage, message: ev.message, model: ev.model }))
            } else if (ev.event === 'delta') {
              setStreamText((prev) => prev + (ev.delta || ''))
              setStreamMeta((prev) => ({
                ...prev,
                stage: 'streaming',
                chars: ev.chars || 0,
                elapsed: ev.elapsed_seconds || 0,
                message: `正在实时逐字编写 ${sid} V4.6 七栏提示词...`,
              }))
            }
          },
        }
      )
      await onRefresh?.()
      await loadSegment(sid)
      if (res) {
        const fixHint = res.auto_fixes?.length ? `（已自动执行 ${res.auto_fixes.length} 项格式预清洗）` : ''
        setMsg(
          `${sid} 流式写稿完成 (${res.provider}/${res.model}${res.duration_seconds ? ` · ${Number(res.duration_seconds).toFixed(1)}s` : ''})${fixHint}，0-Token 硬检：${res.validation?.passed ? '通过' : '发现待修项'}。`
        )
      }
    } catch (err) {
      if (err.name === 'AbortError') {
        setMsg(`已手动停止 ${sid} 流式生成`)
      } else {
        setErrMsg(`流式写稿失败：${err.message}`)
      }
    } finally {
      setStreaming(false)
      setBusy(false)
      setAiAction('')
      abortRef.current = null
    }
  }

  function stopStreamGenerate() {
    abortRef.current?.abort()
  }

  async function runA05Review(autoRepair = true, force = false) {
    if (!projectId || !selectedId) return
    setBusy(true)
    setAiAction('review')
    setErrMsg('')
    setMsg('正在执行去重 A05 独立审查（聚焦道具与站位连续性，≥95分 P0=0 立即放行，未达标自动定点返修≤2轮）...')
    try {
      const res = await api(`/api/projects/${projectId}/segments/${selectedId}/review`, {
        method: 'POST',
        body: JSON.stringify({ auto_repair: autoRepair, max_rounds: 2, force }),
      })
      setLiveReview(res)
      await loadSegment(selectedId, { preserveReview: true })
      setViewTab('qa')
      const dedupHint = res.deduplicated ? '（SHA-256 指纹未变 · 0 Token 复用已通过结果）' : ''
      setMsg(
        res.passed
          ? `A05 审查放行！总分 ${res.total_score}/100，P0 = 0，已解锁闸门 2。${dedupHint}`
          : `A05 审查退回（总分 ${res.total_score}/100，P0 = ${res.p0_count}）：${(res.fail_reasons || []).join('；')}`
      )
      onRefresh?.()
    } catch (err) {
      setErrMsg(`A05 审查失败：${err.message}`)
    } finally {
      setBusy(false)
      setAiAction('')
    }
  }

  async function startBatchPipeline() {
    if (!projectId) return
    setBusy(true)
    setErrMsg('')
    try {
      const allIds =
        segments?.length > 0
          ? segments.map((s) => s.segment_id)
          : plannedSegments.map((s) => s.segment_id)
      const res = await api(`/api/projects/${projectId}/pipeline/start`, {
        method: 'POST',
        body: JSON.stringify({
          segment_ids: allIds,
          mode: pipelineMode,
          concurrency: Number(concurrency),
          auto_review: true,
          auto_repair: true,
          auto_compile: true,
          skip_writing_if_exists: skipExisting,
          extra_instructions: extraInstr,
        }),
      })
      setPipelineState(res.pipeline)
      setShowLogs(true)
      setMsg(`已启动非阻塞并发流水线（并发=${concurrency}，模式=${pipelineMode}），就绪段立即并行推进`)
    } catch (err) {
      setErrMsg(`启动流水线失败：${err.message}`)
    } finally {
      setBusy(false)
    }
  }

  async function cancelBatchPipeline() {
    try {
      const res = await api(`/api/projects/${projectId}/pipeline/cancel`, { method: 'POST' })
      setPipelineState(res.pipeline)
      setMsg('已停止当前并发流水线')
    } catch (err) {
      setErrMsg(`停止失败：${err.message}`)
    }
  }

  const val = detail?.validation
  const parsed = val?.parsed
  const jobs = pipelineState?.jobs || []
  const isRunning = Boolean(pipelineState?.running)
  const currentEpisodeCode = selectedId?.includes('-') ? selectedId.split('-')[0] : 'EP01'
  const activePlan = plannedSegments.find((p) => p.segment_id.toUpperCase() === selectedId.toUpperCase())

  return (
    <div className="space-y-4">
      {/* Top Batch Non-Blocking Pipeline Control Bar */}
      <div className="studio-panel rounded-2xl p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="flex items-center gap-2">
              <Zap className={`h-4 w-4 ${isRunning ? 'text-emerald-600 animate-pulse' : 'text-blue-600'}`} />
              <h2 className="text-sm font-semibold text-slate-900">非阻塞并发制片队列（单段隔离 · 实时流式写稿 · ≥95分放行）</h2>
            </div>
            <p className="mt-0.5 text-xs text-slate-500">
              默认开启「已有TXT直通审查」保护人工定稿不被覆盖；新段自动走流式写稿 → 0-Token 预清洗硬检 → SHA-256 去重 A05 审查 → V4.6 编译。
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2 text-xs">
            <select
              value={pipelineMode}
              onChange={(e) => setPipelineMode(e.target.value)}
              className="input-ceramic rounded-lg px-2.5 py-1.5 text-xs"
            >
              <option value="parallel_fast">全并发极速</option>
              <option value="rolling_chain">接力并发（写完即接下段）</option>
            </select>
            <label className="flex items-center gap-1 text-xs text-slate-600">
              并发
              <input
                type="number"
                min="1"
                max="6"
                value={concurrency}
                onChange={(e) => setConcurrency(e.target.value)}
                className="input-ceramic w-12 rounded-lg px-2 py-1 font-mono"
              />
            </label>
            <label className="flex items-center gap-1.5 text-xs font-medium text-slate-700">
              <input type="checkbox" checked={skipExisting} onChange={(e) => setSkipExisting(e.target.checked)} />
              保护已有TXT（直通审查）
            </label>
            {isRunning ? (
              <button
                type="button"
                onClick={cancelBatchPipeline}
                className="flex items-center gap-1 rounded-xl bg-rose-600 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-rose-500"
              >
                <Square className="h-3 w-3" /> 停止队列
              </button>
            ) : (
              <button
                type="button"
                disabled={busy}
                onClick={startBatchPipeline}
                className="btn-sapphire flex items-center gap-1.5 rounded-xl px-3.5 py-1.5 text-xs font-medium"
              >
                <Zap className="h-3.5 w-3.5" /> 启动并发流水线
              </button>
            )}
            <button
              type="button"
              onClick={() => setShowLogs(!showLogs)}
              className="btn-ceramic flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-xs"
            >
              日志 {showLogs ? <ChevronUp className="h-3 w-3" /> : <ChevronDown className="h-3 w-3" />}
            </button>
          </div>
        </div>

        {jobs.length > 0 && (
          <div className="flex flex-wrap gap-2 pt-1">
            {jobs.map((j) => {
              const st = STAGE_STYLE[j.stage] || STAGE_STYLE.queued
              return (
                <button
                  key={j.segment_id}
                  type="button"
                  onClick={() => loadSegment(j.segment_id)}
                  title={j.message}
                  className={`flex items-center gap-2 rounded-lg border px-2.5 py-1 text-[11px] font-medium transition hover:brightness-95 ${st.cls}`}
                >
                  <span className="font-mono font-bold">{j.segment_id}</span>
                  <span>{st.label}</span>
                  {j.score !== null && j.score !== undefined && (
                    <span className="rounded bg-white/80 px-1.5 py-0.5 font-mono text-[10px]">
                      {j.score}分{j.deduplicated ? '·缓存' : ''}
                    </span>
                  )}
                  {j.elapsed_seconds > 0 && (
                    <span className="font-mono text-[10px] opacity-75">{j.elapsed_seconds}s</span>
                  )}
                </button>
              )
            })}
          </div>
        )}

        {showLogs && pipelineState?.logs?.length > 0 && (
          <div className="max-h-36 overflow-auto rounded-xl border border-slate-200 bg-slate-50 p-3 font-mono text-[11px] text-slate-600 space-y-1">
            {pipelineState.logs.slice(-25).map((l, i) => (
              <div key={i}>
                <span className="text-slate-400">[{l.at?.slice(11, 19)}]</span> {l.text}
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Director Instruction + Quick New Segment Bar */}
      <div className="studio-panel rounded-2xl p-4">
        <div className="grid grid-cols-1 gap-2.5 md:grid-cols-12">
          <div className="md:col-span-3">
            <label className="text-[11px] font-medium text-slate-500">当前目标集段（可直接输入新段号）</label>
            <div className="mt-1 flex gap-1.5">
              <input
                value={newSegId || selectedId}
                onChange={(e) => setNewSegId(e.target.value.toUpperCase())}
                placeholder="如 EP01-S01"
                className="input-ceramic w-full rounded-lg px-3 py-1.5 font-mono text-xs font-semibold text-blue-700"
              />
              {newSegId && newSegId !== selectedId && (
                <button
                  type="button"
                  onClick={() => {
                    loadSegment(newSegId)
                    setNewSegId('')
                  }}
                  className="btn-ceramic shrink-0 rounded-lg px-2.5 py-1.5 text-xs"
                >
                  切换
                </button>
              )}
            </div>
          </div>

          <div className="md:col-span-6">
            <label className="text-[11px] font-medium text-slate-500">导演指令 / 返修要求（流式生成时直接生效）</label>
            <input
              value={extraInstr}
              onChange={(e) => setExtraInstr(e.target.value)}
              placeholder="例如：不要一直拍侧面，镜04给一个正面近景，注意脸保持哑光不要发亮..."
              className="input-ceramic mt-1 w-full rounded-lg px-3 py-1.5 text-xs"
            />
          </div>

          <div className="flex items-end gap-2 md:col-span-3">
            {streaming ? (
              <button
                type="button"
                onClick={stopStreamGenerate}
                className="flex w-full items-center justify-center gap-1.5 rounded-xl bg-rose-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-rose-500"
              >
                <Square className="h-3.5 w-3.5" /> 停止流式输出
              </button>
            ) : (
              <button
                type="button"
                disabled={busy}
                onClick={() => runStreamGenerate(newSegId || selectedId, extraInstr)}
                className="btn-sapphire flex w-full items-center justify-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-medium"
              >
                <Wand2 className="h-3.5 w-3.5" /> 流式生成 {newSegId || selectedId}
              </button>
            )}
          </div>
        </div>
      </div>

      {msg && (
        <div className="flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-xs text-emerald-800">
          <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" /> {msg}
        </div>
      )}
      {errMsg && (
        <div className="flex items-center gap-2 rounded-xl border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs text-rose-800">
          <XCircle className="h-4 w-4 shrink-0 text-rose-600" /> {errMsg}
        </div>
      )}

      {/* LIVE STREAMING REAL-TIME CANVAS */}
      {streaming && (
        <div className="studio-panel rounded-2xl border-blue-300 p-5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
            <div className="flex items-center gap-2 text-xs font-semibold text-blue-700">
              <Loader2 className="h-4 w-4 animate-spin text-blue-600" />
              <span>{streamMeta?.message || `正在实时流式输出 ${selectedId}...`}</span>
            </div>
            <span className="font-mono text-xs text-slate-500 tabular-nums">
              已输出 {streamMeta?.chars || streamText.length} 字 · 耗时 {streamMeta?.elapsed || 0}s
            </span>
          </div>
          <pre className="max-h-[480px] overflow-auto whitespace-pre-wrap rounded-xl border border-blue-100 bg-slate-50/80 p-4 font-mono text-xs leading-relaxed text-slate-800">
            {streamText || '正在初始化干净会话并读取本段原声冻结清单，即将逐字输出【场景】...'}
          </pre>
        </div>
      )}

      {/* ACTIVE SEGMENT WORKBENCH */}
      {!streaming && detail ? (
        <div className="space-y-4">
          <div className="studio-panel rounded-2xl p-5 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex flex-wrap items-center gap-2">
                <span className="rounded-lg bg-blue-600 px-2.5 py-1 font-mono text-xs font-bold text-white">
                  {selectedId}
                </span>
                {val?.passed ? (
                  <span className="flex items-center gap-1 rounded-full border border-emerald-200 bg-emerald-50 px-3 py-1 text-xs font-semibold text-emerald-700">
                    <CheckCircle2 className="h-3.5 w-3.5" /> 0-Token 硬检通过
                  </span>
                ) : (
                  <span className="flex items-center gap-1 rounded-full border border-rose-200 bg-rose-50 px-3 py-1 text-xs font-semibold text-rose-700">
                    <XCircle className="h-3.5 w-3.5" /> 硬检待修 ({val?.errors?.length || 0})
                  </span>
                )}
                <span className="font-mono text-xs text-slate-500 tabular-nums">
                  {parsed?.shot_count || 0} 镜 · {parsed?.char_count || 0} 字 · {parsed?.english_word_count || 0} 英文词
                </span>
                {detail.gate2_status && (
                  <span className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${
                    detail.gate2_status.approved
                      ? 'border-emerald-200 bg-emerald-50 text-emerald-700'
                      : 'border-amber-200 bg-amber-50 text-amber-800'
                  }`}>
                    {detail.gate2_status.approved
                      ? `闸门2放行 (A05 ${detail.gate2_status.total_score ?? '≥95'}分)`
                      : '闸门2待终审'}
                  </span>
                )}
              </div>

              {/* Action & Export Toolbar */}
              <div className="flex flex-wrap items-center gap-1.5">
                {!val?.passed && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={runAutoSanitize}
                    className="btn-ceramic flex items-center gap-1 rounded-xl px-3 py-1.5 text-xs font-semibold text-blue-700"
                    title="0-Token 自动补齐说话人尖括号、转译禁词并对齐原声标点"
                  >
                    <Wrench className="h-3.5 w-3.5 text-blue-600" /> 0-Token 一键修格式
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => runA05Review(true, false)}
                  disabled={busy}
                  className="flex items-center gap-1.5 rounded-xl bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
                >
                  {aiAction === 'review' ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <ShieldCheck className="h-3.5 w-3.5" />}
                  A05 独立审查 (≥95放行)
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setEditMode(false)
                    setViewTab('tts')
                  }}
                  className="btn-ceramic flex items-center gap-1 rounded-xl px-2.5 py-1.5 text-xs font-medium text-blue-700"
                  title="使用 Gemini 3.8 TTS 合成多角色对白试听并校验 30 秒节奏"
                >
                  <Volume2 className="h-3.5 w-3.5 text-blue-600" /> 对白试听
                </button>
                <button type="button" onClick={copyFullPrompt} className="btn-ceramic flex items-center gap-1 rounded-xl px-2.5 py-1.5 text-xs font-medium">
                  <Copy className="h-3.5 w-3.5 text-blue-600" /> 复制TXT
                </button>
                <button
                  type="button"
                  onClick={() => triggerBrowserDownload(exportDownloadUrl(projectId, { kind: 'segment_txt', segment_id: selectedId }))}
                  className="btn-ceramic flex items-center gap-1 rounded-xl px-2.5 py-1.5 text-xs font-medium"
                >
                  <Download className="h-3.5 w-3.5 text-slate-600" /> 导出.txt
                </button>
                <button
                  type="button"
                  onClick={() => triggerBrowserDownload(exportDownloadUrl(projectId, { kind: 'segment_docx', segment_id: selectedId }))}
                  className="btn-ceramic flex items-center gap-1 rounded-xl px-2.5 py-1.5 text-xs font-medium"
                >
                  <FileDown className="h-3.5 w-3.5 text-blue-600" /> 导出Word
                </button>
                <button
                  type="button"
                  onClick={() => triggerBrowserDownload(exportDownloadUrl(projectId, { kind: 'episode_docx', episode: currentEpisodeCode }))}
                  className="btn-ceramic flex items-center gap-1 rounded-xl px-2.5 py-1.5 text-xs font-medium"
                  title={`导出 ${currentEpisodeCode} 整集分析+分段+七栏汇总 Word 文档`}
                >
                  <FileDown className="h-3.5 w-3.5 text-indigo-600" /> {currentEpisodeCode}整集Word
                </button>
                <button type="button" onClick={() => openInIde(1)} className="btn-ceramic flex items-center gap-1 rounded-xl px-2.5 py-1.5 text-xs font-medium">
                  <ExternalLink className="h-3.5 w-3.5 text-blue-600" /> IDE精修
                </button>
                <button type="button" onClick={openInFinder} className="btn-ceramic rounded-xl p-1.5" title="在 Finder 定位">
                  <FolderOpen className="h-3.5 w-3.5 text-slate-600" />
                </button>
                <button
                  type="button"
                  onClick={() => setEditMode(!editMode)}
                  className="btn-ceramic rounded-xl px-2.5 py-1.5 text-xs font-medium"
                >
                  {editMode ? '退出编辑' : '网页编辑'}
                </button>
                <button type="button" onClick={buildCleanPacket} disabled={busy} className="btn-ceramic rounded-xl p-1.5" title="查看干净上下文包">
                  <Package className="h-3.5 w-3.5 text-slate-600" />
                </button>
              </div>
            </div>

            {/* 30-Second Visual Shot Timeline */}
            {parsed?.shots?.length > 0 && (
              <div className="space-y-1 pt-1">
                <div className="flex items-center justify-between font-mono text-[10px] text-slate-400">
                  <span>00.00s</span>
                  <span>30.00s 镜头时间轴（点击任意镜直达 Antigravity IDE 对应行）</span>
                  <span>30.00s</span>
                </div>
                <div className="flex h-6 w-full gap-0.5 overflow-hidden rounded-lg border border-slate-200 bg-slate-100 p-0.5">
                  {parsed.shots.map((sh) => {
                    const pct = Math.max(3, (sh.duration / 30) * 100)
                    const hasDlg = (sh.dialogues?.length || 0) > 0
                    return (
                      <button
                        key={sh.shot_no}
                        type="button"
                        onClick={() => openInIde(sh.line_no)}
                        style={{ width: `${pct}%` }}
                        title={`镜${sh.shot_no} ${sh.start}–${sh.end}s (${sh.duration}s) ${sh.title}`}
                        className={`flex items-center justify-center truncate rounded px-1 font-mono text-[10px] font-bold transition hover:brightness-95 ${
                          hasDlg
                            ? 'bg-blue-600 text-white'
                            : 'bg-sky-100 text-sky-800 border border-sky-200'
                        }`}
                      >
                        {sh.shot_no}
                      </button>
                    )
                  })}
                </div>
              </div>
            )}

            {val?.errors?.length > 0 && (
              <div className="space-y-1 rounded-xl border border-rose-200 bg-rose-50 p-3 text-xs text-rose-800">
                {val.errors.map((e, i) => <div key={i}>• {e}</div>)}
              </div>
            )}
            {val?.notes?.length > 0 && (
              <div className="space-y-1 rounded-xl border border-slate-200 bg-slate-50 p-3 text-[11px] text-slate-600">
                {val.notes.map((n, i) => <div key={i}>• {n}</div>)}
              </div>
            )}
          </div>

          {editMode ? (
            <div className="studio-panel rounded-2xl p-4 space-y-3">
              <textarea
                rows={22}
                value={draftText}
                onChange={(e) => setDraftText(e.target.value)}
                className="input-ceramic w-full rounded-xl p-4 font-mono text-xs leading-relaxed text-slate-800"
              />
              <div className="flex justify-end gap-2">
                <button type="button" onClick={() => setEditMode(false)} className="btn-ceramic rounded-xl px-4 py-2 text-xs">取消</button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={saveEdits}
                  className="btn-sapphire flex items-center gap-1.5 rounded-xl px-4 py-2 text-xs font-medium"
                >
                  <Save className="h-3.5 w-3.5" /> 保存并重跑硬检
                </button>
              </div>
            </div>
          ) : (
            <div className="studio-panel rounded-2xl p-5">
              <div className="mb-4 flex flex-wrap items-center gap-2 border-b border-slate-100 pb-3 text-xs">
                <button
                  type="button"
                  onClick={() => setViewTab('shots')}
                  className={`rounded-lg px-3 py-1.5 font-medium ${viewTab === 'shots' ? 'bg-blue-600 text-white' : 'text-slate-600 hover:bg-slate-100'}`}
                >
                  时间码逐镜视图 ({parsed?.shot_count || 0} 镜)
                </button>
                <button
                  type="button"
                  onClick={() => setViewTab('slots')}
                  className={`rounded-lg px-3 py-1.5 font-medium ${viewTab === 'slots' ? 'bg-blue-600 text-white' : 'text-slate-600 hover:bg-slate-100'}`}
                >
                  V4.6 绑定槽位与七栏全文
                </button>
                <button
                  type="button"
                  onClick={() => setViewTab('tts')}
                  className={`flex items-center gap-1 rounded-lg px-3 py-1.5 font-medium ${viewTab === 'tts' ? 'bg-blue-600 text-white' : 'text-slate-600 hover:bg-slate-100'}`}
                >
                  <Volume2 className="h-3.5 w-3.5" /> 对白试听 (Gemini 3.8 TTS)
                </button>
                {(detail.qa_report_content || liveReview) && (
                  <button
                    type="button"
                    onClick={() => setViewTab('qa')}
                    className={`rounded-lg px-3 py-1.5 font-medium ${viewTab === 'qa' ? 'bg-emerald-600 text-white' : 'text-slate-600 hover:bg-slate-100'}`}
                  >
                    A05 审查报告 {liveReview ? `(${liveReview.total_score}分)` : ''}
                  </button>
                )}
                {packet && (
                  <button
                    type="button"
                    onClick={() => setViewTab('packet')}
                    className={`rounded-lg px-3 py-1.5 font-medium ${viewTab === 'packet' ? 'bg-blue-600 text-white' : 'text-slate-600 hover:bg-slate-100'}`}
                  >
                    干净上下文包 (~{(packet.estimated_input_tokens / 1000).toFixed(1)}k Tok)
                  </button>
                )}
              </div>

              {viewTab === 'shots' && (
                <div className="space-y-3">
                  {(parsed?.shots || []).map((sh) => (
                    <div key={sh.shot_no} className="studio-card rounded-xl p-4">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <span className="rounded-md bg-blue-50 px-2 py-0.5 font-mono text-xs font-bold text-blue-700">
                            镜{String(sh.shot_no).padStart(2, '0')}
                          </span>
                          <span className="flex items-center gap-1 font-mono text-xs text-slate-500 tabular-nums">
                            <Clock className="h-3 w-3 text-blue-600" /> {sh.start.toFixed(2)}–{sh.end.toFixed(2)}s ({sh.duration}s)
                          </span>
                          <span className="text-sm font-semibold text-slate-900">{sh.title}</span>
                        </div>
                        <button
                          type="button"
                          onClick={() => openInIde(sh.line_no)}
                          className="text-[11px] font-medium text-blue-600 hover:underline"
                        >
                          在 IDE 精修此镜 (L{sh.line_no}) →
                        </button>
                      </div>
                      <div className="mt-2 space-y-1.5 text-xs leading-relaxed text-slate-700">
                        {sh.body.map((b, i) => (
                          <p
                            key={i}
                            className={
                              b.includes('{') && b.includes('}')
                                ? 'rounded bg-emerald-50/70 px-2 py-1 font-mono text-emerald-900'
                                : b.startsWith('声音')
                                ? 'text-blue-800/90'
                                : ''
                            }
                          >
                            {b}
                          </p>
                        ))}
                      </div>
                    </div>
                  ))}
                </div>
              )}

              {viewTab === 'slots' && (
                <div className="space-y-4">
                  <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
                    {['场景', '人设', '道具'].map((sec) => (
                      <div key={sec} className="surface-recessed rounded-xl p-3">
                        <div className="text-xs font-bold text-blue-700">【{sec}】V4.6 顶部槽位</div>
                        <div className="mt-2 space-y-1 font-mono text-xs text-slate-700">
                          {(parsed?.v46_slots?.[sec] || []).length > 0
                            ? parsed.v46_slots[sec].map((s, i) => <div key={i}>{s}</div>)
                            : <div className="text-slate-400">使用行内原文定位</div>}
                        </div>
                      </div>
                    ))}
                  </div>
                  <pre className="max-h-[540px] overflow-auto whitespace-pre-wrap rounded-xl border border-slate-200 bg-slate-50/70 p-4 font-mono text-xs leading-relaxed text-slate-800">
                    {detail.content}
                  </pre>
                </div>
              )}

              {viewTab === 'tts' && (
                <TableReadPanel
                  projectId={projectId}
                  segmentId={selectedId}
                  contentRevision={contentRevision}
                />
              )}

              {viewTab === 'qa' && (liveReview || detail.qa_report_content) && (
                <div className="space-y-3">
                  {liveReview && (
                    <div className={`rounded-xl border p-4 text-xs ${liveReview.passed ? 'border-emerald-200 bg-emerald-50 text-emerald-900' : 'border-rose-200 bg-rose-50 text-rose-900'}`}>
                      <div className="flex flex-wrap items-center justify-between gap-2 font-bold">
                        <span>{liveReview.passed ? 'A05 独立终审通过（道具与站位一致 · 已解锁闸门 2）' : 'A05 独立终审退回（闸门 2 锁定）'}</span>
                        <span className="font-mono">总分 {liveReview.total_score}/100 · P0={liveReview.p0_count} · 轮次 {liveReview.rounds_run}{liveReview.deduplicated ? ' · 指纹去重' : ''}</span>
                      </div>
                      {liveReview.review?.summary && <p className="mt-2">{liveReview.review.summary}</p>}
                    </div>
                  )}
                  <div className="flex justify-end gap-2">
                    <button
                      type="button"
                      onClick={() => triggerBrowserDownload(exportDownloadUrl(projectId, { kind: 'review_docx', segment_id: selectedId }))}
                      className="btn-ceramic flex items-center gap-1 rounded-lg px-3 py-1.5 text-xs font-medium"
                    >
                      <FileDown className="h-3.5 w-3.5 text-blue-600" /> 下载审查报告 (.docx)
                    </button>
                  </div>
                  {detail.qa_report_content && (
                    <pre className="max-h-[520px] overflow-auto whitespace-pre-wrap rounded-xl border border-slate-200 bg-slate-50 p-4 font-mono text-xs leading-relaxed text-slate-800">
                      {detail.qa_report_content}
                    </pre>
                  )}
                </div>
              )}

              {viewTab === 'packet' && packet && (
                <div className="space-y-3 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-blue-200 bg-blue-50 p-3 text-blue-900">
                    <span>
                      <Sparkles className="mr-1 inline h-3.5 w-3.5 text-blue-600" />
                      干净上下文包（仅当集剧本切片 + 上段末两镜 + 本集文字锚点），预估 ≈ {packet.estimated_input_tokens.toLocaleString()} Tokens
                    </span>
                    <span className="font-mono text-[11px]">{packet.packet_file}</span>
                  </div>
                  <pre className="max-h-[500px] overflow-auto whitespace-pre-wrap rounded-xl border border-slate-200 bg-slate-50 p-4 font-mono text-[11px] text-slate-700">
                    {JSON.stringify(packet, null, 2)}
                  </pre>
                </div>
              )}
            </div>
          )}
        </div>
      ) : !streaming ? (
        /* Unwritten Planned Segment Card — Ready to Stream Immediately! */
        <div className="studio-panel rounded-2xl p-6 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <span className="rounded-md bg-blue-50 px-2.5 py-1 font-mono text-xs font-bold text-blue-700">{selectedId}</span>
              <h3 className="mt-2 text-base font-semibold text-slate-900">该集段尚未生成七栏提示词 — 可一键实时流式编写</h3>
              <p className="mt-1 text-xs text-slate-500">
                点击右侧「立即流式编写 {selectedId}」，将在网页内逐字实时写出完整 30 秒七栏提示词，并自动完成 0-Token 格式清洗与硬检。
              </p>
            </div>
            <button
              type="button"
              disabled={busy}
              onClick={() => runStreamGenerate(selectedId, extraInstr)}
              className="btn-sapphire flex items-center gap-1.5 rounded-xl px-4 py-2.5 text-xs font-semibold"
            >
              <Wand2 className="h-4 w-4" /> 立即流式编写 {selectedId}
            </button>
          </div>

          {activePlan && (
            <div className="surface-recessed rounded-xl p-4 space-y-2 text-xs">
              <div className="font-semibold text-slate-800">
                本段规划预览：场次 {(activePlan.scene_ids || []).join(', ') || '无'} · 共 {activePlan.english_words} 英文词 · {activePlan.dramatic_beat}
              </div>
              <div className="space-y-1 font-mono text-[11px] text-slate-700">
                {(activePlan.frozen_dialogue || []).map((d, i) => (
                  <div key={i}>
                    &lt;{(d.speakers || []).join('/')}&gt; ({d.type}) {'{'}{d.text}{'}'}
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      ) : null}
    </div>
  )
}
