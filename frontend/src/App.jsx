import React, { useEffect, useMemo, useRef, useState } from 'react'
import {
  Scissors,
  Image as ImageIcon,
  FileCode2,
  Rocket,
  Settings2,
  RefreshCw,
  Wifi,
  WifiOff,
  KeyRound,
  FolderOpen,
  ExternalLink,
  Cpu,
  ChevronRight,
  Zap,
  BookOpen,
  FileDown,
  Download,
  Archive,
  Chrome,
  FolderSync,
  FileText,
  CheckCircle2,
} from 'lucide-react'
import { api, connectWs, exportDownloadUrl, setStoredPin, triggerBrowserDownload } from './api'
import ScriptTab from './components/ScriptTab'
import Gate1AssetsTab from './components/Gate1AssetsTab'
import PromptsTab from './components/PromptsTab'
import Gate2XiaoiceTab from './components/Gate2XiaoiceTab'
import KnowledgeHubTab from './components/KnowledgeHubTab'
import SettingsTab from './components/SettingsTab'

const ALL_PIPELINE_STEPS = [
  { id: 'plan', step: '01', label: '剧本与导演分析', sub: '上传 · 流式分析 · 拆段', icon: Scissors, modes: ['standard_two_gate', 'prompt_and_qa_only'] },
  { id: 'gate1', step: '02', label: '资产核图与生图', sub: '9222提表 · 上传 · 回抓', icon: ImageIcon, modes: ['standard_two_gate', 'prompt_and_qa_only'] },
  { id: 'prompts', step: '03', label: '七栏流式导演台', sub: '实时写稿 · ≥95分审查', icon: FileCode2, modes: ['standard_two_gate', 'prompt_and_qa_only', 'xiaoice_batch_exec_only'] },
  { id: 'gate2', step: '04', label: '小冰编译与投产', sub: 'JSON槽位 · 防重台账', icon: Rocket, modes: ['standard_two_gate', 'xiaoice_batch_exec_only'] },
  { id: 'system', step: '05', label: '系统与经验库', sub: '额度 · API · R01–R24', icon: Settings2, modes: ['standard_two_gate', 'prompt_and_qa_only', 'xiaoice_batch_exec_only'] },
]

const MODE_LABELS = {
  standard_two_gate: '全流程双闸模式',
  prompt_and_qa_only: '前段创作+审查模式',
  xiaoice_batch_exec_only: '小冰投产执行模式',
}

function ZxSculpturalMark() {
  return (
    <svg viewBox="0 0 120 120" className="h-7 w-7 shrink-0" fill="none" aria-hidden="true">
      <defs>
        <linearGradient id="zxGradZ" x1="20" y1="22" x2="100" y2="98" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#0A1E5E" />
          <stop offset="42%" stopColor="#1D4ED8" />
          <stop offset="100%" stopColor="#38BDF8" />
        </linearGradient>
        <linearGradient id="zxGradX" x1="22" y1="24" x2="98" y2="96" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#93C5FD" />
          <stop offset="55%" stopColor="#3B82F6" />
          <stop offset="100%" stopColor="#1E40AF" />
        </linearGradient>
      </defs>
      <path d="M24 26 C36 26 47 38 60 60 C73 82 84 94 96 94" stroke="url(#zxGradX)" strokeWidth="13" strokeLinecap="round" />
      <path d="M24 28 H84 C90 28 92 34 88 39 L32 81 C28 86 30 92 36 92 H96" stroke="#FFFFFF" strokeWidth="18" strokeLinecap="round" strokeLinejoin="round" opacity="0.82" />
      <path d="M24 28 H84 C90 28 92 34 88 39 L32 81 C28 86 30 92 36 92 H96" stroke="url(#zxGradZ)" strokeWidth="13" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

export default function App() {
  const [health, setHealth] = useState(null)
  const [agyStatus, setAgyStatus] = useState(null)
  const [projects, setProjects] = useState([])
  const [desktopHelperRoot, setDesktopHelperRoot] = useState('')
  const [projectId, setProjectId] = useState('')
  const [projectDetail, setProjectDetail] = useState(null)
  const [segmentation, setSegmentation] = useState(null)

  const [activeTab, setActiveTab] = useState('plan')
  const [systemSubTab, setSystemSubTab] = useState('settings')
  const [activeSegmentId, setActiveSegmentId] = useState('EP01-S01')
  const [selectedAnalysisScope, setSelectedAnalysisScope] = useState('EP01')
  const [exportEp, setExportEp] = useState('EP01')

  const [wsConnected, setWsConnected] = useState(false)
  const [lastFileEvent, setLastFileEvent] = useState(null)
  const [livePipeline, setLivePipeline] = useState(null)
  const [liveStreamHint, setLiveStreamHint] = useState(null)
  const [workflowMode, setWorkflowMode] = useState('standard_two_gate')
  const [toast, setToast] = useState('')

  const [pinModalOpen, setPinModalOpen] = useState(false)
  const [pinInput, setPinInput] = useState('')
  const [pinError, setPinError] = useState('')
  const [pinVersion, setPinVersion] = useState(0)

  const refreshTimerRef = useRef(null)

  function showToast(text) {
    setToast(text)
    setTimeout(() => setToast((cur) => (cur === text ? '' : cur)), 4000)
  }

  async function loadProjectBundle(chosenId) {
    if (!chosenId) return
    const [detail, segRes] = await Promise.all([
      api(`/api/projects/${chosenId}`).catch(() => null),
      api(`/api/projects/${chosenId}/segmentation`).catch(() => ({ segmentation: null })),
    ])
    setProjectDetail(detail)
    setSegmentation(segRes?.segmentation || null)
    if (detail?.pipeline) setLivePipeline(detail.pipeline)
    const firstWritten = detail?.segments?.[0]?.segment_id
    const firstPlanned = segRes?.segmentation?.episodes?.[0]?.segments?.[0]?.segment_id
    if (firstWritten || firstPlanned) {
      setActiveSegmentId((prev) => prev || firstWritten || firstPlanned)
    }
  }

  async function loadAll(targetId = projectId) {
    try {
      const [h, p] = await Promise.all([
        api('/api/health').catch(() => null),
        api('/api/projects'),
      ])
      setHealth(h)
      if (h?.workflow_mode) setWorkflowMode(h.workflow_mode)
      const list = p.projects || []
      setProjects(list)
      setDesktopHelperRoot(p.desktop_helper_root || h?.desktop_helper_root || '')
      const chosen = targetId || list.find((x) => x.id === 'In_the_Frame')?.id || list[0]?.id || ''
      if (chosen) {
        setProjectId(chosen)
        await loadProjectBundle(chosen)
      }
      api('/api/agy/status').then(setAgyStatus).catch(() => {})
    } catch (err) {
      if (err?.pinRequired) {
        setPinModalOpen(true)
      }
    }
  }

  function scheduleDebouncedRefresh(targetId) {
    if (!targetId) return
    if (refreshTimerRef.current) clearTimeout(refreshTimerRef.current)
    refreshTimerRef.current = setTimeout(() => {
      refreshTimerRef.current = null
      loadProjectBundle(targetId)
    }, 350)
  }

  useEffect(() => {
    loadAll()
    return () => {
      if (refreshTimerRef.current) clearTimeout(refreshTimerRef.current)
    }
  }, [])

  useEffect(() => {
    let ws
    try {
      ws = connectWs((msg) => {
        if (msg.type === 'pipeline_update' && (!projectId || msg.project_id === projectId)) {
          setLivePipeline(msg.snapshot)
          if (msg.snapshot && !msg.snapshot.running && projectId) {
            scheduleDebouncedRefresh(projectId)
          }
        }
        if (msg.type === 'llm_stream' && (!projectId || msg.project_id === projectId)) {
          if (msg.event === 'delta') {
            setLiveStreamHint({
              label: msg.segment_id || msg.scope || 'AI',
              chars: msg.chars || 0,
              elapsed: msg.elapsed_seconds || 0,
            })
          } else if (msg.event === 'done') {
            setLiveStreamHint(null)
          }
        }
        if (
          msg.type === 'file_changed' ||
          msg.type === 'segment_generated' ||
          msg.type === 'segment_reviewed' ||
          msg.type === 'assets_downloaded' ||
          msg.type === 'script_uploaded' ||
          msg.type === 'analysis_generated'
        ) {
          setLastFileEvent({ ...msg, ts: Date.now() })
          if (projectId) {
            scheduleDebouncedRefresh(projectId)
          }
        }
      })
      ws.onopen = () => setWsConnected(true)
      ws.onclose = () => setWsConnected(false)
    } catch {
      setWsConnected(false)
    }
    return () => ws?.close()
  }, [projectId, pinVersion])

  async function switchProject(nextId) {
    setProjectId(nextId)
    setActiveSegmentId('EP01-S01')
    await loadProjectBundle(nextId)
  }

  async function quickSwitchMode(nextMode) {
    setWorkflowMode(nextMode)
    const allowed = ALL_PIPELINE_STEPS.filter((s) => s.modes.includes(nextMode))
    if (!allowed.some((s) => s.id === activeTab) && allowed[0]) {
      setActiveTab(allowed[0].id)
    }
    try {
      await api('/api/settings', {
        method: 'PUT',
        body: JSON.stringify({ workflow_mode: nextMode }),
      })
      setHealth((prev) => (prev ? { ...prev, workflow_mode: nextMode } : prev))
    } catch {
      // ignore
    }
  }

  async function openProjectInFinder() {
    const rootDir = projectDetail?.project?.root_dir
    if (!rootDir) return
    try {
      await api('/api/open-in-finder', { method: 'POST', body: JSON.stringify({ path: rootDir }) })
      showToast(`已在 Finder 打开：${rootDir}`)
    } catch (err) {
      showToast(`打开 Finder 失败：${err.message}`)
    }
  }

  async function openProjectInIde() {
    const rootDir = projectDetail?.project?.root_dir
    if (!rootDir) return
    try {
      await api('/api/open-in-ide', { method: 'POST', body: JSON.stringify({ path: rootDir, line: 1 }) })
      showToast('已在 Antigravity IDE 打开当前剧目目录')
    } catch (err) {
      showToast(`打开 IDE 失败：${err.message}`)
    }
  }

  async function organizeProjectFolders() {
    if (!projectId) return
    try {
      const res = await api(`/api/projects/${projectId}/organize`, { method: 'POST' })
      await loadProjectBundle(projectId)
      showToast(`目录已标准化（01_原剧本 ~ 07_独立审查报告），归档整理 ${res.moved_prompts?.length || 0} 项文件`)
    } catch (err) {
      showToast(`整理目录失败：${err.message}`)
    }
  }

  async function launchDedicatedChrome() {
    try {
      const res = await api('/api/cdp/launch-studio-chrome', {
        method: 'POST',
        body: JSON.stringify({ project_id: projectId, port: 9222 }),
      })
      showToast(res.message)
      loadAll(projectId)
    } catch (err) {
      showToast(`启动 9222 浏览器失败：${err.message}`)
    }
  }

  async function submitPin(e) {
    e.preventDefault()
    setPinError('')
    try {
      await api('/api/auth/verify-pin', {
        method: 'POST',
        body: JSON.stringify({ pin: pinInput }),
      })
      setStoredPin(pinInput)
      setPinVersion((v) => v + 1)
      setPinModalOpen(false)
      setPinInput('')
      loadAll()
    } catch (err) {
      setPinError(err.message || 'PIN 码不正确')
    }
  }

  // Merge planned segments (from Gate 0) and written .txt segments into a unified Episode Tree for Left Rail
  const writtenMap = useMemo(() => {
    const m = {}
    for (const s of projectDetail?.segments || []) {
      m[s.segment_id.toUpperCase()] = s
    }
    return m
  }, [projectDetail?.segments])

  const plannedSegmentsFlat = useMemo(() => {
    const out = []
    for (const ep of segmentation?.episodes || []) {
      for (const s of ep.segments || []) {
        out.push(s)
      }
    }
    return out
  }, [segmentation])

  const episodeGroups = useMemo(() => {
    const map = new Map()
    for (const ep of segmentation?.episodes || []) {
      const epCode = ep.episode.toUpperCase()
      if (!map.has(epCode)) map.set(epCode, { episode: epCode, title: ep.title_zh || ep.title_en || '', items: [] })
      const grp = map.get(epCode)
      for (const s of ep.segments || []) {
        const sid = s.segment_id.toUpperCase()
        const written = writtenMap[sid]
        grp.items.push({
          segment_id: sid,
          words: s.english_words,
          written: Boolean(written),
          qa_score: written?.qa_score || projectDetail?.project?.segment_reviews?.[sid]?.total_score || null,
        })
      }
    }
    // Also include any written segments not in segmentation.json
    for (const s of projectDetail?.segments || []) {
      const sid = s.segment_id.toUpperCase()
      const epCode = sid.split('-')[0] || 'EP01'
      if (!map.has(epCode)) map.set(epCode, { episode: epCode, title: '', items: [] })
      const grp = map.get(epCode)
      if (!grp.items.some((x) => x.segment_id === sid)) {
        grp.items.push({
          segment_id: sid,
          words: null,
          written: true,
          qa_score: s.qa_score || projectDetail?.project?.segment_reviews?.[sid]?.total_score || null,
        })
      }
    }
    return Array.from(map.values())
  }, [segmentation, writtenMap, projectDetail?.segments, projectDetail?.project?.segment_reviews])

  const visibleSteps = useMemo(
    () => ALL_PIPELINE_STEPS.filter((s) => s.modes.includes(workflowMode)),
    [workflowMode]
  )

  const runningCount = livePipeline?.counts?.running || 0
  const currentProject = projectDetail?.project
  const cdpOnline = Boolean(health?.chrome_cdp?.connected)

  useEffect(() => {
    if (activeSegmentId?.includes('-')) {
      setExportEp(activeSegmentId.split('-')[0])
    }
  }, [activeSegmentId])

  return (
    <div className="flex min-h-screen flex-col text-slate-900">
      {/* TOP CERAMIC PIPELINE BAR */}
      <header className="surface-chrome sticky top-0 z-30 border-b">
        <div className="mx-auto flex max-w-[1640px] flex-wrap items-center justify-between gap-2.5 px-4 py-2">
          {/* Brand + Project Selector + Directory Actions */}
          <div className="flex flex-wrap items-center gap-2.5">
            <div className="flex items-center gap-2">
              <ZxSculpturalMark />
              <div>
                <div className="flex items-center gap-1.5">
                  <span className="bg-gradient-to-r from-[#0A1E5E] via-[#1D4ED8] to-[#3B82F6] bg-clip-text text-sm font-bold tracking-tight text-transparent">
                    ZX Studio
                  </span>
                  <span className="rounded border border-blue-200 bg-blue-50 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-blue-700">
                    V2.5
                  </span>
                </div>
              </div>
            </div>

            <span className="text-slate-300">/</span>

            <select
              value={projectId}
              onChange={(e) => switchProject(e.target.value)}
              className="input-ceramic rounded-lg px-2.5 py-1.5 text-xs font-semibold text-slate-800"
            >
              {projects.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name} ({p.segment_count}段)
                </option>
              ))}
            </select>

            {currentProject && (
              <div className="flex items-center gap-1">
                <button
                  type="button"
                  onClick={organizeProjectFolders}
                  title="整理归档项目目录（01_原剧本 ~ 07_独立审查报告）"
                  className="btn-ceramic flex items-center gap-1 rounded-lg px-2 py-1.5 text-[11px] font-medium"
                >
                  <FolderSync className="h-3.5 w-3.5 text-blue-600" /> 整理目录
                </button>
                <button
                  type="button"
                  onClick={openProjectInFinder}
                  title={`在 Finder 中打开：${currentProject.root_dir}`}
                  className="btn-ceramic flex items-center gap-1 rounded-lg px-2 py-1.5 text-[11px] font-medium"
                >
                  <FolderOpen className="h-3.5 w-3.5 text-slate-600" /> Finder
                </button>
                <button
                  type="button"
                  onClick={openProjectInIde}
                  title="在 Antigravity IDE 中打开"
                  className="btn-ceramic flex items-center gap-1 rounded-lg px-2 py-1.5 text-[11px] font-medium"
                >
                  <ExternalLink className="h-3.5 w-3.5 text-blue-600" /> IDE
                </button>
              </div>
            )}
          </div>

          {/* Connected Linear Pipeline Navigation */}
          <nav className="flex items-center gap-1 overflow-x-auto">
            {visibleSteps.map((step, idx) => {
              const Icon = step.icon
              const active = activeTab === step.id
              return (
                <React.Fragment key={step.id}>
                  <button
                    type="button"
                    onClick={() => setActiveTab(step.id)}
                    className={`flex items-center gap-2 rounded-xl border px-3 py-1.5 text-left transition ${
                      active
                        ? 'border-blue-300 bg-white text-blue-700 shadow-sm'
                        : 'border-transparent text-slate-600 hover:bg-white/60 hover:text-slate-900'
                    }`}
                  >
                    <span className={`flex h-5 w-5 items-center justify-center rounded-md font-mono text-[10px] font-bold ${
                      active ? 'bg-blue-600 text-white' : 'bg-slate-200/70 text-slate-600'
                    }`}>
                      {step.step}
                    </span>
                    <div>
                      <div className="flex items-center gap-1 text-xs font-semibold leading-none">
                        <Icon className="h-3 w-3" />
                        <span>{step.label}</span>
                      </div>
                      <div className="mt-0.5 text-[10px] text-slate-400">{step.sub}</div>
                    </div>
                  </button>
                  {idx < visibleSteps.length - 1 && (
                    <ChevronRight className="h-3.5 w-3.5 shrink-0 text-slate-300" />
                  )}
                </React.Fragment>
              )
            })}
          </nav>

          {/* Right Status & Mode Controls */}
          <div className="flex flex-wrap items-center gap-1.5">
            {liveStreamHint && (
              <span className="flex items-center gap-1 rounded-full border border-blue-200 bg-blue-50 px-2.5 py-1 font-mono text-[11px] font-semibold text-blue-700 animate-pulse">
                <Zap className="h-3 w-3" /> {liveStreamHint.label} 流式 {liveStreamHint.chars}字
              </span>
            )}
            {runningCount > 0 && (
              <button
                type="button"
                onClick={() => setActiveTab('prompts')}
                className="flex items-center gap-1 rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-1 text-[11px] font-semibold text-emerald-700 animate-pulse"
              >
                <Zap className="h-3 w-3" /> 队列中 ({runningCount})
              </button>
            )}

            <select
              value={workflowMode}
              onChange={(e) => quickSwitchMode(e.target.value)}
              className="input-ceramic rounded-lg px-2 py-1.5 text-[11px] font-medium"
            >
              {Object.entries(MODE_LABELS).map(([k, label]) => (
                <option key={k} value={k}>{label}</option>
              ))}
            </select>

            <button
              type="button"
              onClick={() => { setActiveTab('system'); setSystemSubTab('settings') }}
              className="btn-ceramic flex items-center gap-1 rounded-lg px-2.5 py-1.5 font-mono text-[11px]"
              title={agyStatus?.summary || '配置模型与额度'}
            >
              <Cpu className="h-3 w-3 text-blue-600" />
              <span>{health?.llm?.provider === 'antigravity_cli' ? 'agy' : health?.llm?.provider}</span>
              {agyStatus?.gemini_weekly_remaining && health?.llm?.provider === 'antigravity_cli' && (
                <span className="rounded bg-blue-50 px-1 text-[10px] font-bold text-blue-700">
                  {agyStatus.gemini_weekly_remaining}
                </span>
              )}
            </button>

            <span className={`flex items-center gap-1 rounded-full border px-2 py-1 text-[10px] font-medium ${
              wsConnected ? 'border-emerald-200 bg-emerald-50 text-emerald-700' : 'border-slate-200 bg-slate-100 text-slate-500'
            }`}>
              {wsConnected ? <Wifi className="h-3 w-3" /> : <WifiOff className="h-3 w-3" />}
              {wsConnected ? '同步' : '离线'}
            </span>

            <button
              type="button"
              onClick={() => loadAll(projectId)}
              className="btn-ceramic rounded-lg p-1.5"
              title="刷新状态"
            >
              <RefreshCw className="h-3.5 w-3.5 text-slate-600" />
            </button>
          </div>
        </div>
      </header>

      {toast && (
        <div className="fixed bottom-5 right-5 z-50 rounded-xl border border-blue-200 bg-white/95 px-4 py-2.5 text-xs font-medium text-slate-800 shadow-xl backdrop-blur">
          {toast}
        </div>
      )}

      {/* THREE-COLUMN CERAMIC WORKBENCH LAYOUT */}
      <div className="mx-auto grid w-full max-w-[1640px] flex-1 grid-cols-1 gap-4 px-4 py-4 xl:grid-cols-12">
        {/* LEFT RAIL (2 cols): Episode & Segment Navigation Tree */}
        <aside className="space-y-3 xl:col-span-2">
          <div className="studio-panel rounded-2xl p-3.5 space-y-3">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-slate-800">剧集与分镜导航树</span>
              <span className="font-mono text-[10px] text-slate-400">
                {(projectDetail?.segments || []).length} 已成稿
              </span>
            </div>

            {/* Quick Director Analysis Shortcuts */}
            <div className="space-y-1 border-b border-slate-100 pb-2.5">
              <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">导演分析文档</div>
              <button
                type="button"
                onClick={() => {
                  setSelectedAnalysisScope('ALL')
                  setActiveTab('plan')
                }}
                className={`flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 text-left text-xs transition ${
                  activeTab === 'plan' && selectedAnalysisScope === 'ALL'
                    ? 'bg-blue-50 font-semibold text-blue-700'
                    : 'text-slate-600 hover:bg-slate-50'
                }`}
              >
                <span className="flex items-center gap-1.5"><FileText className="h-3.5 w-3.5 text-blue-600" /> 全剧统筹分析</span>
                <span className="font-mono text-[10px] text-slate-400">ALL</span>
              </button>
              <button
                type="button"
                onClick={() => {
                  setSelectedAnalysisScope(exportEp || 'EP01')
                  setActiveTab('plan')
                }}
                className={`flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 text-left text-xs transition ${
                  activeTab === 'plan' && selectedAnalysisScope !== 'ALL'
                    ? 'bg-blue-50 font-semibold text-blue-700'
                    : 'text-slate-600 hover:bg-slate-50'
                }`}
              >
                <span className="flex items-center gap-1.5"><FileText className="h-3.5 w-3.5 text-indigo-600" /> 单集导演分析</span>
                <span className="font-mono text-[10px] text-slate-400">{exportEp}</span>
              </button>
            </div>

            {/* Episode -> Segment List */}
            <div className="max-h-[560px] space-y-2.5 overflow-auto pr-0.5">
              {episodeGroups.length > 0 ? (
                episodeGroups.slice(0, 12).map((grp) => (
                  <div key={grp.episode} className="space-y-1">
                    <div className="flex items-center justify-between px-1">
                      <span className="font-mono text-[11px] font-bold text-slate-700">{grp.episode}</span>
                      <span className="truncate max-w-[110px] text-[10px] text-slate-400">{grp.title}</span>
                    </div>
                    <div className="space-y-1">
                      {grp.items.map((it) => {
                        const selected = activeTab === 'prompts' && activeSegmentId.toUpperCase() === it.segment_id
                        return (
                          <button
                            key={it.segment_id}
                            type="button"
                            onClick={() => {
                              setActiveSegmentId(it.segment_id)
                              setActiveTab('prompts')
                            }}
                            className={`flex w-full items-center justify-between rounded-lg border px-2.5 py-1.5 text-left text-xs transition ${
                              selected
                                ? 'border-blue-500 bg-blue-50 font-semibold text-blue-800 shadow-xs'
                                : it.written
                                ? 'border-slate-200/80 bg-white text-slate-700 hover:border-blue-300'
                                : 'border-dashed border-slate-200 bg-slate-50/60 text-slate-500 hover:border-blue-300'
                            }`}
                          >
                            <span className="font-mono text-[11px]">{it.segment_id}</span>
                            {it.qa_score ? (
                              <span className="rounded bg-emerald-50 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-emerald-700">
                                {it.qa_score}分
                              </span>
                            ) : it.written ? (
                              <span className="rounded bg-blue-50 px-1.5 py-0.5 text-[10px] font-medium text-blue-700">
                                已成稿
                              </span>
                            ) : (
                              <span className="text-[10px] text-slate-400">待写</span>
                            )}
                          </button>
                        )
                      })}
                    </div>
                  </div>
                ))
              ) : (
                <div className="py-6 text-center text-[11px] text-slate-400">
                  上传或拆段后在此显示全集树
                </div>
              )}
            </div>
          </div>
        </aside>

        {/* CENTER MAIN STUDIO CANVAS (8 cols) */}
        <main className="min-w-0 xl:col-span-8">
          {activeTab === 'plan' && (
            <ScriptTab
              key={projectId}
              projectId={projectId}
              projectDetail={projectDetail}
              desktopHelperRoot={desktopHelperRoot}
              selectedAnalysisScope={selectedAnalysisScope}
              onSelectAnalysisScope={setSelectedAnalysisScope}
              onProjectCreated={(newProj) => loadAll(newProj.id)}
              onRefresh={() => loadAll(projectId)}
              onLaunchToPrompts={(segId) => {
                if (segId) setActiveSegmentId(segId)
                setActiveTab('prompts')
              }}
            />
          )}

          {activeTab === 'gate1' && (
            <Gate1AssetsTab
              key={projectId}
              projectId={projectId}
              project={currentProject}
              health={health}
              onRefresh={() => loadAll(projectId)}
              onOpenSettings={() => {
                setActiveTab('system')
                setSystemSubTab('settings')
              }}
            />
          )}

          {activeTab === 'prompts' && (
            <PromptsTab
              key={projectId}
              projectId={projectId}
              project={currentProject}
              segments={projectDetail?.segments || []}
              plannedSegments={plannedSegmentsFlat}
              activeSegmentId={activeSegmentId}
              onSelectSegment={setActiveSegmentId}
              lastFileEvent={lastFileEvent}
              livePipeline={livePipeline}
              onRefresh={() => loadAll(projectId)}
            />
          )}

          {activeTab === 'gate2' && (
            <Gate2XiaoiceTab
              key={projectId}
              projectId={projectId}
              project={currentProject}
              segments={projectDetail?.segments || []}
              onRefresh={() => loadAll(projectId)}
            />
          )}

          {activeTab === 'system' && (
            <div className="space-y-4">
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => setSystemSubTab('settings')}
                  className={`flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-semibold transition ${
                    systemSubTab === 'settings' ? 'bg-blue-600 text-white shadow-sm' : 'btn-ceramic'
                  }`}
                >
                  <Settings2 className="h-3.5 w-3.5" /> 执行引擎、API 与工作区配置
                </button>
                <button
                  type="button"
                  onClick={() => setSystemSubTab('knowledge')}
                  className={`flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-semibold transition ${
                    systemSubTab === 'knowledge' ? 'bg-blue-600 text-white shadow-sm' : 'btn-ceramic'
                  }`}
                >
                  <BookOpen className="h-3.5 w-3.5" /> 短剧技能库 &amp; R01–R24 风险路由中心
                </button>
              </div>
              {systemSubTab === 'settings' ? (
                <SettingsTab
                  health={health}
                  agyStatus={agyStatus}
                  onSettingsChanged={() => loadAll(projectId)}
                />
              ) : (
                <KnowledgeHubTab
                  key={projectId}
                  projectId={projectId}
                  segments={projectDetail?.segments || []}
                />
              )}
            </div>
          )}
        </main>

        {/* RIGHT CONTEXT & DOCUMENT EXPORT INSPECTOR (2 cols) */}
        <aside className="space-y-3 xl:col-span-2">
          {/* 1. One-Click Document Export & Delivery Center */}
          <div className="studio-panel rounded-2xl p-4 space-y-3">
            <div className="flex items-center justify-between">
              <span className="flex items-center gap-1.5 text-xs font-semibold text-slate-900">
                <FileDown className="h-3.5 w-3.5 text-blue-600" /> 文档导出与交付中心
              </span>
            </div>
            <p className="text-[11px] leading-relaxed text-slate-500">
              一键在浏览器直接导出 Word (.docx)、Markdown (.md)、单段 TXT 或整剧压缩包。
            </p>

            <div className="space-y-2 text-xs">
              <div className="flex items-center justify-between gap-1.5">
                <span className="text-[11px] text-slate-500">目标集数</span>
                <input
                  value={exportEp}
                  onChange={(e) => setExportEp(e.target.value.toUpperCase())}
                  className="input-ceramic w-20 rounded-md px-2 py-1 font-mono text-xs font-semibold text-blue-700"
                />
              </div>

              <button
                type="button"
                disabled={!projectId}
                onClick={() => triggerBrowserDownload(exportDownloadUrl(projectId, { kind: 'episode_docx', episode: exportEp }))}
                className="btn-sapphire flex w-full items-center justify-center gap-1.5 rounded-xl px-3 py-2 text-xs font-medium"
              >
                <FileDown className="h-3.5 w-3.5" /> 下载 {exportEp} 整集 Word (.docx)
              </button>

              <button
                type="button"
                disabled={!projectId}
                onClick={() => triggerBrowserDownload(exportDownloadUrl(projectId, { kind: 'episode_md', episode: exportEp }))}
                className="btn-ceramic flex w-full items-center justify-center gap-1.5 rounded-xl px-3 py-1.5 text-xs font-medium"
              >
                <Download className="h-3.5 w-3.5 text-slate-600" /> 下载 {exportEp} 整集 Markdown (.md)
              </button>

              <button
                type="button"
                disabled={!projectId || !activeSegmentId}
                onClick={() => triggerBrowserDownload(exportDownloadUrl(projectId, { kind: 'segment_txt', segment_id: activeSegmentId }))}
                className="btn-ceramic flex w-full items-center justify-center gap-1.5 rounded-xl px-3 py-1.5 text-xs font-medium"
              >
                <Download className="h-3.5 w-3.5 text-blue-600" /> 下载当前 {activeSegmentId}.txt
              </button>

              <button
                type="button"
                disabled={!projectId}
                onClick={() => triggerBrowserDownload(exportDownloadUrl(projectId, { kind: 'analysis_docx', episode: selectedAnalysisScope }))}
                className="btn-ceramic flex w-full items-center justify-center gap-1.5 rounded-xl px-3 py-1.5 text-xs font-medium"
              >
                <FileDown className="h-3.5 w-3.5 text-indigo-600" /> 下载导演分析 Word (.docx)
              </button>

              <button
                type="button"
                disabled={!projectId}
                onClick={() => triggerBrowserDownload(exportDownloadUrl(projectId, { kind: 'project_bundle_zip' }))}
                className="btn-ceramic flex w-full items-center justify-center gap-1.5 rounded-xl px-3 py-1.5 text-xs font-semibold text-slate-800"
              >
                <Archive className="h-3.5 w-3.5 text-emerald-600" /> 打包下载全剧交付包 (.zip)
              </button>
            </div>
          </div>

          {/* 2. Dedicated 9222 Studio Browser Quick Card */}
          <div className="studio-panel rounded-2xl p-4 space-y-2.5 text-xs">
            <div className="flex items-center justify-between">
              <span className="font-semibold text-slate-800">专属工作台浏览器</span>
              <span className={`rounded-full px-2 py-0.5 font-mono text-[10px] font-semibold ${
                cdpOnline ? 'bg-emerald-50 text-emerald-700' : 'bg-slate-100 text-slate-500'
              }`}>
                {cdpOnline ? `9222在线(${health.chrome_cdp.tab_count}页)` : '待启动'}
              </span>
            </div>
            <p className="text-[11px] leading-relaxed text-slate-500">
              独立配置目录保存飞书与小冰企微登录态，免弹窗提表与回抓生图。
            </p>
            <button
              type="button"
              onClick={launchDedicatedChrome}
              className="btn-ceramic flex w-full items-center justify-center gap-1.5 rounded-xl px-3 py-2 text-xs font-medium text-blue-700"
            >
              <Chrome className="h-3.5 w-3.5 text-blue-600" />
              {cdpOnline ? '聚焦 9222 专属浏览器' : '启动 9222 专属浏览器'}
            </button>
          </div>

          {/* 3. Studio Telemetry & Token Savings */}
          <div className="studio-panel rounded-2xl p-4 space-y-2 text-xs">
            <div className="font-semibold text-slate-800">本剧实时状态与省 Token 统计</div>
            <div className="space-y-1.5 pt-1 font-mono text-[11px] text-slate-600">
              <div className="flex justify-between">
                <span>0-Token 累计节省</span>
                <span className="font-bold text-blue-700">
                  {((projectDetail?.token_ledger?.estimated_saved_tokens || 0) / 10000).toFixed(1)} 万
                </span>
              </div>
              <div className="flex justify-between">
                <span>闸门 1 资产状态</span>
                <span className={currentProject?.gate1_approved ? 'text-emerald-700 font-semibold' : 'text-amber-700'}>
                  {currentProject?.gate1_approved ? '已放行' : `待核 ${projectDetail?.assets_summary?.flagged_count || 0} 项`}
                </span>
              </div>
              <div className="flex justify-between">
                <span>闸门 2 过审段落</span>
                <span className="font-semibold text-emerald-700">
                  {(currentProject?.gate2_approved_segments || []).length} 段
                </span>
              </div>
              <div className="flex items-center gap-1 pt-1 text-[10px] text-slate-400">
                <CheckCircle2 className="h-3 w-3 text-emerald-600" />
                <span>V4.6 预清洗与防覆盖保护已开启</span>
              </div>
            </div>
          </div>
        </aside>
      </div>

      {/* LAN PIN Unlock Modal */}
      {pinModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4 backdrop-blur-sm">
          <form onSubmit={submitPin} className="studio-panel w-full max-w-sm space-y-4 rounded-2xl p-6">
            <div className="flex items-center gap-2 text-sm font-semibold text-slate-900">
              <KeyRound className="h-4 w-4 text-blue-600" /> 局域网访问验证
            </div>
            <p className="text-xs text-slate-500">当前工作台已开启局域网 PIN 保护，请输入访问码继续。</p>
            <input
              type="password"
              required
              autoFocus
              value={pinInput}
              onChange={(e) => setPinInput(e.target.value)}
              placeholder="输入访问 PIN 码"
              className="input-ceramic w-full rounded-lg px-3 py-2 font-mono text-sm"
            />
            {pinError && <div className="text-xs text-rose-600">{pinError}</div>}
            <button type="submit" className="btn-sapphire w-full rounded-lg py-2 text-xs font-semibold">
              解锁工作台
            </button>
          </form>
        </div>
      )}
    </div>
  )
}
