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
  Sparkles,
  Palette,
  User,
  ShieldCheck,
  Puzzle,
  Plus,
  Lock,
} from 'lucide-react'
import {
  api,
  applyUiThemeToDom,
  connectWs,
  exportDownloadUrl,
  getSessionByokKey,
  loadStoredTheme,
  saveStoredTheme,
  setSessionByokKey,
  setStoredPin,
  triggerBrowserDownload,
} from './api'
import QuickStudioTab from './components/QuickStudioTab'
import ScriptTab from './components/ScriptTab'
import Gate1AssetsTab from './components/Gate1AssetsTab'
import PromptsTab from './components/PromptsTab'
import AutomationHubTab from './components/AutomationHubTab'
import KnowledgeHubTab from './components/KnowledgeHubTab'
import SettingsTab from './components/SettingsTab'
import ThemeCustomizer from './components/ThemeCustomizer'
import AccountModal from './components/AccountModal'

const ALL_PIPELINE_STEPS = [
  {
    id: 'quick',
    step: '01',
    label: '高自由创作台',
    sub: '剧本 · 多图 · 链接直出',
    icon: Sparkles,
    modes: ['standard_two_gate', 'prompt_and_qa_only', 'xiaoice_batch_exec_only'],
  },
  {
    id: 'plan',
    step: '02',
    label: '剧本与拆段',
    sub: '上传 · 流式分析 · 拆段',
    icon: Scissors,
    modes: ['standard_two_gate', 'prompt_and_qa_only'],
  },
  {
    id: 'gate1',
    step: '03',
    label: '资产与生图',
    sub: '人设 · 场景 · 道具核图',
    icon: ImageIcon,
    modes: ['standard_two_gate', 'prompt_and_qa_only'],
  },
  {
    id: 'prompts',
    step: '04',
    label: '分镜精修台',
    sub: '集段写稿 · A05 审查',
    icon: FileCode2,
    modes: ['standard_two_gate', 'prompt_and_qa_only', 'xiaoice_batch_exec_only'],
  },
  {
    id: 'automation',
    step: '05',
    label: 'API 与自动化',
    sub: '小冰 · Higgsfield · Liblib',
    icon: Rocket,
    modes: ['standard_two_gate', 'prompt_and_qa_only', 'xiaoice_batch_exec_only'],
  },
  {
    id: 'knowledge',
    step: '06',
    label: '管理员知识库',
    sub: '思考 Skill · 影视知识',
    icon: BookOpen,
    modes: ['standard_two_gate', 'prompt_and_qa_only', 'xiaoice_batch_exec_only'],
  },
  {
    id: 'system',
    step: '07',
    label: '互通与局域网',
    sub: 'Antigravity · zxxdrama',
    icon: Settings2,
    modes: ['standard_two_gate', 'prompt_and_qa_only', 'xiaoice_batch_exec_only'],
  },
]

/**
 * Exact Unchanged Original ZX Sculptural Mark (matches ui-design-preview/zx-symbol-mark.svg)
 */
function ZxSculpturalMark() {
  return (
    <svg viewBox="0 0 120 120" className="h-8 w-8 shrink-0" fill="none" aria-label="ZX Studio Logo">
      <defs>
        <linearGradient id="zMarkV3" x1="20" y1="22" x2="100" y2="98" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#0A1E5E" />
          <stop offset="38%" stopColor="#1749CF" />
          <stop offset="74%" stopColor="#3B82F6" />
          <stop offset="100%" stopColor="#7DD3FC" />
        </linearGradient>
        <linearGradient id="xMarkV3" x1="22" y1="24" x2="98" y2="96" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#BAE6FD" />
          <stop offset="50%" stopColor="#60A5FA" />
          <stop offset="100%" stopColor="#1D4ED8" />
        </linearGradient>
      </defs>
      <path
        d="M24 26 C36 26 47 38 60 60 C73 82 84 94 96 94"
        stroke="url(#xMarkV3)"
        strokeWidth="13"
        strokeLinecap="round"
        fill="none"
      />
      <path
        d="M24 28 H84 C90 28 92 34 88 39 L32 81 C28 86 30 92 36 92 H96"
        stroke="#F4F8FF"
        strokeWidth="18"
        strokeLinecap="round"
        strokeLinejoin="round"
        fill="none"
        opacity="0.65"
      />
      <path
        d="M24 28 H84 C90 28 92 34 88 39 L32 81 C28 86 30 92 36 92 H96"
        stroke="url(#zMarkV3)"
        strokeWidth="13"
        strokeLinecap="round"
        strokeLinejoin="round"
        fill="none"
      />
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

  const [activeTab, setActiveTab] = useState('quick')
  const [activeSegmentId, setActiveSegmentId] = useState('EP01-S01')
  const [selectedAnalysisScope, setSelectedAnalysisScope] = useState('EP01')
  const [exportEp, setExportEp] = useState('EP01')
  const [handoffPrompt, setHandoffPrompt] = useState('')
  const [handoffAssets, setHandoffAssets] = useState([])
  const [handoffSkillInstr, setHandoffSkillInstr] = useState('')

  // Quick Create Project Modal
  const [newProjOpen, setNewProjOpen] = useState(false)
  const [newProjName, setNewProjName] = useState('')
  const [creatingProj, setCreatingProj] = useState(false)

  // Account & Theme State
  const [currentUser, setCurrentUser] = useState(null)
  const [googleBridge, setGoogleBridge] = useState(null)
  const [authSummary, setAuthSummary] = useState(null)
  const [accountModalOpen, setAccountModalOpen] = useState(false)
  const [themeOpen, setThemeOpen] = useState(false)
  const [uiTheme, setUiTheme] = useState(() => loadStoredTheme())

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

  const [byokOpen, setByokOpen] = useState(false)
  const [byokInput, setByokInput] = useState(() => getSessionByokKey())
  const [byokActive, setByokActive] = useState(() => Boolean(getSessionByokKey()))

  const refreshTimerRef = useRef(null)

  useEffect(() => {
    applyUiThemeToDom(uiTheme)
    saveStoredTheme(uiTheme)
  }, [uiTheme])

  function showToast(text) {
    setToast(text)
    setTimeout(() => setToast((cur) => (cur === text ? '' : cur)), 4200)
  }

  async function loadAuthMe() {
    try {
      const me = await api('/api/auth/me')
      setCurrentUser(me.user || null)
      setGoogleBridge(me.google_bridge || null)
      setAuthSummary(me.auth_summary || null)
      if (me.user?.ui_theme && Object.keys(me.user.ui_theme).length > 0) {
        setUiTheme((prev) => ({ ...prev, ...me.user.ui_theme }))
      }
    } catch {
      // ignore
    }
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
      loadAuthMe()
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
              label: msg.segment_id || msg.scope || 'Gemini 4',
              chars: msg.chars || 0,
              elapsed: msg.elapsed_seconds || 0,
            })
          } else if (msg.event === 'done' || msg.event === 'complete') {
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

  async function handleQuickCreateProject(e) {
    e.preventDefault()
    if (!newProjName.trim()) return
    setCreatingProj(true)
    try {
      const res = await api('/api/projects', {
        method: 'POST',
        body: JSON.stringify({ name: newProjName.trim(), use_desktop_helper: false }),
      })
      const newId = res?.project?.id || res?.id
      setNewProjOpen(false)
      setNewProjName('')
      await loadAll(newId)
      showToast(`已创建新短剧项目：${res?.project?.name || newId}`)
    } catch (err) {
      showToast(`新建剧目失败：${err.message}`)
    } finally {
      setCreatingProj(false)
    }
  }

  async function saveThemeToAccount() {
    if (!currentUser) return
    try {
      await api('/api/auth/profile', {
        method: 'PATCH',
        body: JSON.stringify({ ui_theme: uiTheme }),
      })
      showToast('已将当前蓝白渐变配色同步保存到您的账号配置')
    } catch (e) {
      showToast(`保存配色失败：${e.message}`)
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
      showToast(`目录已标准化整理（归档 ${res.moved_prompts?.length || 0} 项文件）`)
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
      showToast(`启动 9222 托管浏览器失败：${err.message}`)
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
  const publicMode = Boolean(health?.public_mode)
  const cdpOnline = Boolean(health?.chrome_cdp?.connected)
  const lanHost = publicMode ? 'PUBLIC' : (health?.lan_status?.hostname || health?.studio_name || 'zxxdrama')
  const isAdmin = Boolean(currentUser?.is_admin || currentUser?.role === 'admin')

  function saveByokKey(e) {
    e?.preventDefault?.()
    const clean = byokInput.trim()
    setSessionByokKey(clean)
    setByokActive(Boolean(clean))
    setByokOpen(false)
    showToast(clean ? '已启用当前会话 BYOK Gemini Key（仅存本机浏览器会话，不上传保存）' : '已清除当前会话 BYOK Key，恢复默认引擎')
    loadAll()
  }

  useEffect(() => {
    if (activeSegmentId?.includes('-')) {
      setExportEp(activeSegmentId.split('-')[0])
    }
  }, [activeSegmentId])

  return (
    <div className="flex min-h-screen flex-col text-slate-900">
      {/* TOP ZX BLUE-WHITE CERAMIC BAR */}
      <header className="surface-chrome sticky top-0 z-30 border-b">
        <div className="mx-auto flex max-w-[1720px] flex-wrap items-center justify-between gap-2.5 px-4 py-2">
          {/* Brand (UNCHANGED ZX Sculptural Logo) + LAN Host + Project Selector */}
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => setActiveTab('quick')}
              className="flex items-center gap-2 text-left"
            >
              <ZxSculpturalMark />
              <div>
                <div className="flex items-center gap-1.5">
                  <span className="zx-gradient-text text-sm font-extrabold tracking-tight">ZX Studio</span>
                  <span className="rounded-full border border-blue-200 bg-blue-50/90 px-2 py-0.5 font-mono text-[10px] font-bold text-blue-700">
                    {lanHost}
                  </span>
                </div>
                <div className="text-[10px] font-medium text-slate-400">AI 短剧导演工作台</div>
              </div>
            </button>

            <span className="text-slate-300">/</span>

            <div className="flex items-center gap-1">
              <select
                value={projectId}
                onChange={(e) => switchProject(e.target.value)}
                aria-label="选择短剧项目"
                className="input-ceramic rounded-lg px-2.5 py-1.5 text-xs font-semibold text-slate-800"
              >
                {projects.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name} ({p.segment_count}段)
                  </option>
                ))}
              </select>
              <button
                type="button"
                onClick={() => setNewProjOpen(true)}
                title="快速新建短剧项目"
                className="btn-ceramic flex items-center gap-0.5 rounded-lg px-2 py-1.5 text-[11px] font-semibold text-blue-700"
              >
                <Plus className="h-3.5 w-3.5" /> 新建
              </button>
            </div>

            {currentProject && !publicMode && (
              <div className="hidden items-center gap-1 2xl:flex">
                <button
                  type="button"
                  onClick={organizeProjectFolders}
                  title="整理归档项目目录"
                  className="btn-ceramic flex items-center gap-1 rounded-lg px-2 py-1.5 text-[11px] font-medium"
                >
                  <FolderSync className="h-3.5 w-3.5 text-blue-600" /> 整理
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

          {/* Connected Linear Navigation */}
          <nav className="flex items-center gap-1 overflow-x-auto">
            {visibleSteps.map((step, idx) => {
              const Icon = step.icon
              const active = activeTab === step.id
              return (
                <React.Fragment key={step.id}>
                  <button
                    type="button"
                    onClick={() => setActiveTab(step.id)}
                    className={`flex items-center gap-1.5 rounded-xl border px-2.5 py-1.5 text-left transition ${
                      active
                        ? 'border-blue-300 bg-white text-blue-700 shadow-sm'
                        : 'border-transparent text-slate-600 hover:bg-white/70 hover:text-slate-900'
                    }`}
                  >
                    <span
                      className={`flex h-5 w-5 items-center justify-center rounded-md font-mono text-[10px] font-bold ${
                        active ? 'btn-sapphire' : 'bg-slate-200/70 text-slate-600'
                      }`}
                    >
                      {step.step}
                    </span>
                    <div>
                      <div className="flex items-center gap-1 text-xs font-semibold leading-none">
                        <Icon className="h-3 w-3" />
                        <span>{step.label}</span>
                        {step.id === 'knowledge' && !isAdmin && (
                          <Lock className="h-2.5 w-2.5 text-amber-600" title="仅管理员可操作" />
                        )}
                      </div>
                      <div className="mt-0.5 text-[10px] text-slate-400">{step.sub}</div>
                    </div>
                  </button>
                  {idx < visibleSteps.length - 1 && (
                    <ChevronRight className="h-3 w-3 shrink-0 text-slate-300" />
                  )}
                </React.Fragment>
              )
            })}
          </nav>

          {/* Right Controls: Theme Customizer + Google/Account + Model Status + Sync */}
          <div className="flex flex-wrap items-center gap-1.5">
            {liveStreamHint && (
              <span className="flex items-center gap-1 rounded-full border border-blue-200 bg-blue-50 px-2.5 py-1 font-mono text-[11px] font-semibold text-blue-700 animate-pulse">
                <Zap className="h-3 w-3" /> {liveStreamHint.label} {liveStreamHint.chars}字
              </span>
            )}
            {runningCount > 0 && (
              <button
                type="button"
                onClick={() => setActiveTab('prompts')}
                className="flex items-center gap-1 rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-1 text-[11px] font-semibold text-emerald-700 animate-pulse"
              >
                <Zap className="h-3 w-3" /> 队列({runningCount})
              </button>
            )}

            {/* Public Cloud Mode BYOK Gemini Key Button */}
            {publicMode && (
              <button
                type="button"
                onClick={() => setByokOpen(true)}
                className={`flex items-center gap-1 rounded-lg border px-2.5 py-1.5 text-[11px] font-semibold transition ${
                  byokActive
                    ? 'border-emerald-300 bg-emerald-50 text-emerald-700'
                    : 'border-blue-200 bg-blue-50/80 text-blue-700 hover:bg-blue-100/70'
                }`}
                title="公网模式下可填入个人 Gemini API Key（仅存于当前浏览器标签页）"
              >
                <KeyRound className="h-3.5 w-3.5" />
                {byokActive ? 'BYOK 已连接' : '自带 Gemini Key'}
              </button>
            )}

            {/* Theme Color Customizer Button */}
            <button
              type="button"
              onClick={() => setThemeOpen(true)}
              className="btn-ceramic flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-[11px] font-semibold text-blue-700"
              title="自由调节 ZX 蓝白渐变 UI 配色"
            >
              <Palette className="h-3.5 w-3.5" /> 蓝白调色
            </button>

            {/* Account & Google Sign-In Pill */}
            <button
              type="button"
              onClick={() => setAccountModalOpen(true)}
              className={`flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-[11px] font-semibold ${
                currentUser ? 'btn-ceramic text-slate-800' : 'btn-sapphire'
              }`}
            >
              {currentUser ? (
                <>
                  <span
                    className="flex h-4 w-4 items-center justify-center rounded-full text-[9px] font-bold text-white"
                    style={{ backgroundColor: currentUser.avatar_color || '#1D4ED8' }}
                  >
                    {(currentUser.display_name || 'U')[0].toUpperCase()}
                  </span>
                  <span className="max-w-[92px] truncate">{currentUser.display_name}</span>
                  <span
                    className={`rounded px-1 py-0.2 text-[9px] font-bold ${
                      isAdmin ? 'bg-blue-100 text-blue-700' : 'bg-slate-200 text-slate-600'
                    }`}
                  >
                    {isAdmin ? 'Admin' : 'Member'}
                  </span>
                </>
              ) : (
                <>
                  <User className="h-3.5 w-3.5" /> Google / 登录
                </>
              )}
            </button>

            <button
              type="button"
              onClick={() => setActiveTab('system')}
              className="btn-ceramic flex items-center gap-1 rounded-lg px-2 py-1.5 font-mono text-[11px]"
              title="推理引擎与 Antigravity 互通配置"
            >
              <Cpu className="h-3 w-3 text-blue-600" />
              <span>
                {health?.llm?.provider === 'antigravity_cli' ||
                health?.llm?.provider === 'google_account_gemini4'
                  ? 'Gemini4'
                  : health?.llm?.provider === 'simulated_reasoning'
                  ? '模拟推理'
                  : health?.llm?.provider || 'Gemini4'}
              </span>
            </button>

            <span
              className={`flex items-center gap-1 rounded-full border px-2 py-1 text-[10px] font-medium ${
                wsConnected
                  ? 'border-emerald-200 bg-emerald-50 text-emerald-700'
                  : 'border-slate-200 bg-slate-100 text-slate-500'
              }`}
            >
              {wsConnected ? <Wifi className="h-3 w-3" /> : <WifiOff className="h-3 w-3" />}
              {wsConnected ? '同步' : '离线'}
            </span>

            <button
              type="button"
              onClick={() => loadAll(projectId)}
              className="btn-ceramic rounded-lg p-1.5"
              title="刷新工作台状态"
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

      {/* THREE-COLUMN WORKBENCH LAYOUT */}
      <div className="mx-auto grid w-full max-w-[1720px] flex-1 grid-cols-1 gap-4 px-4 py-4 xl:grid-cols-12">
        {/* LEFT RAIL (2 cols) */}
        <aside className="space-y-3 xl:col-span-2">
          <div className="studio-panel rounded-2xl p-3.5 space-y-3">
            <div className="flex items-center justify-between">
              <span className="text-xs font-bold text-slate-800">核心工作台直达</span>
              <span className="font-mono text-[10px] text-slate-400">
                {(projectDetail?.segments || []).length} 段
              </span>
            </div>

            <div className="space-y-1 border-b border-slate-200/60 pb-2.5">
              <button
                type="button"
                onClick={() => setActiveTab('quick')}
                className={`flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 text-left text-xs transition ${
                  activeTab === 'quick'
                    ? 'bg-blue-50 font-bold text-blue-700'
                    : 'text-slate-600 hover:bg-slate-50'
                }`}
              >
                <span className="flex items-center gap-1.5">
                  <Sparkles className="h-3.5 w-3.5 text-blue-600" /> 高自由多模态创作台
                </span>
                <span className="font-mono text-[10px] font-bold text-blue-600">HOT</span>
              </button>
              <button
                type="button"
                onClick={() => setActiveTab('automation')}
                className={`flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 text-left text-xs transition ${
                  activeTab === 'automation'
                    ? 'bg-blue-50 font-semibold text-blue-700'
                    : 'text-slate-600 hover:bg-slate-50'
                }`}
              >
                <span className="flex items-center gap-1.5">
                  <Rocket className="h-3.5 w-3.5 text-indigo-600" /> API &amp; 自动 Skill 搭建
                </span>
                <span className="font-mono text-[10px] text-slate-400">托管</span>
              </button>
              <button
                type="button"
                onClick={() => setActiveTab('knowledge')}
                className={`flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 text-left text-xs transition ${
                  activeTab === 'knowledge'
                    ? 'bg-blue-50 font-semibold text-blue-700'
                    : 'text-slate-600 hover:bg-slate-50'
                }`}
              >
                <span className="flex items-center gap-1.5">
                  <ShieldCheck className="h-3.5 w-3.5 text-blue-600" /> 管理员 Skill &amp; 知识库
                </span>
                <span className="font-mono text-[10px] text-slate-400">{isAdmin ? 'Admin' : '锁'}</span>
              </button>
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
                <span className="flex items-center gap-1.5">
                  <FileText className="h-3.5 w-3.5 text-blue-600" /> 全剧剧本统筹与拆段
                </span>
                <span className="font-mono text-[10px] text-slate-400">ALL</span>
              </button>
            </div>

            {/* Episode -> Segment Tree */}
            <div className="max-h-[500px] space-y-2.5 overflow-auto pr-0.5">
              {episodeGroups.length > 0 ? (
                episodeGroups.slice(0, 12).map((grp) => (
                  <div key={grp.episode} className="space-y-1">
                    <div className="flex items-center justify-between px-1">
                      <span className="font-mono text-[11px] font-bold text-slate-700">{grp.episode}</span>
                      <span className="max-w-[100px] truncate text-[10px] text-slate-400">{grp.title}</span>
                    </div>
                    <div className="space-y-1">
                      {grp.items.map((it) => {
                        const selected =
                          activeTab === 'prompts' && activeSegmentId.toUpperCase() === it.segment_id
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
                <div className="py-5 text-center text-[11px] text-slate-400">
                  上传剧本或同步分集后显示全集树
                </div>
              )}
            </div>
          </div>
        </aside>

        {/* CENTER CANVAS (8 cols) */}
        <main className="min-w-0 xl:col-span-8">
          {activeTab === 'quick' && (
            <QuickStudioTab
              key={projectId}
              projectId={projectId}
              projectDetail={projectDetail}
              agyStatus={agyStatus}
              health={health}
              currentUser={currentUser}
              incomingSkillInstruction={handoffSkillInstr}
              onOpenAccount={() => setAccountModalOpen(true)}
              onSendToAutomation={(txt, assets) => {
                setHandoffPrompt(txt)
                setHandoffAssets(assets || [])
                setActiveTab('automation')
                showToast('已将生成的提示词与绑定参考图带入多平台托管与自动化中心')
              }}
              onRefresh={() => loadAll(projectId)}
            />
          )}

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
              onOpenSettings={() => setActiveTab('system')}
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

          {activeTab === 'automation' && (
            <AutomationHubTab
              key={projectId}
              projectId={projectId}
              project={currentProject}
              segments={projectDetail?.segments || []}
              incomingPrompt={handoffPrompt}
              incomingAssets={handoffAssets}
              onRefresh={() => loadAll(projectId)}
            />
          )}

          {activeTab === 'knowledge' && (
            <KnowledgeHubTab
              key={`${projectId}-${currentUser?.id || 'anon'}-${currentUser?.role || 'guest'}`}
              projectId={projectId}
              segments={projectDetail?.segments || []}
              currentUser={currentUser}
              onOpenAccount={() => setAccountModalOpen(true)}
              onApplySkillToStudio={(skillText) => {
                setHandoffSkillInstr(skillText)
                setActiveTab('quick')
                showToast('已将管理员思考 Skill 注入高自由度创作台')
              }}
            />
          )}

          {activeTab === 'system' && (
            <SettingsTab
              health={health}
              agyStatus={agyStatus}
              onSettingsChanged={() => loadAll(projectId)}
            />
          )}
        </main>

        {/* RIGHT INSPECTOR RAIL (2 cols) */}
        <aside className="space-y-3 xl:col-span-2">
          {/* 1. LAN zxxdrama & Antigravity Bridge Quick Status */}
          <div className="studio-panel rounded-2xl p-3.5 space-y-2 text-xs">
            <div className="flex items-center justify-between">
              <span className="flex items-center gap-1.5 font-bold text-slate-900">
                <Puzzle className="h-3.5 w-3.5 text-blue-600" /> Antigravity &amp; 局域网
              </span>
              <span className="rounded-full bg-blue-50 px-2 py-0.5 font-mono text-[10px] font-bold text-blue-700">
                {lanHost}
              </span>
            </div>
            <div className="surface-recessed rounded-xl px-2.5 py-2 font-mono text-[10px] text-blue-700 space-y-0.5">
              <div className="truncate">{health?.lan_status?.mdns_url || `http://${lanHost}.local:8765`}</div>
              <div className="truncate text-slate-500">
                {health?.lan_status?.lan_url || health?.server_urls?.lan_url || 'http://127.0.0.1:8765'}
              </div>
            </div>
            <button
              type="button"
              onClick={() => setActiveTab('system')}
              className="btn-ceramic w-full rounded-xl py-1.5 text-[11px] font-semibold text-blue-700"
            >
              {health?.antigravity_plugin?.installed
                ? 'Antigravity 插件已互通 ✓'
                : '配置 Antigravity 互通 / 局域网'}
            </button>
          </div>

          {/* 2. Export Center */}
          <div className="studio-panel rounded-2xl p-3.5 space-y-2.5">
            <div className="flex items-center gap-1.5 text-xs font-bold text-slate-900">
              <FileDown className="h-3.5 w-3.5 text-blue-600" /> 制片文档导出交付
            </div>
            <div className="space-y-1.5 text-xs">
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
                onClick={() =>
                  triggerBrowserDownload(exportDownloadUrl(projectId, { kind: 'episode_docx', episode: exportEp }))
                }
                className="btn-sapphire flex w-full items-center justify-center gap-1.5 rounded-xl px-3 py-2 text-xs font-semibold"
              >
                <FileDown className="h-3.5 w-3.5" /> 下载 {exportEp} Word (.docx)
              </button>

              <button
                type="button"
                disabled={!projectId}
                onClick={() =>
                  triggerBrowserDownload(exportDownloadUrl(projectId, { kind: 'episode_md', episode: exportEp }))
                }
                className="btn-ceramic flex w-full items-center justify-center gap-1.5 rounded-xl px-3 py-1.5 text-xs font-medium"
              >
                <Download className="h-3.5 w-3.5 text-slate-600" /> 下载 {exportEp} Markdown
              </button>

              <button
                type="button"
                disabled={!projectId || !activeSegmentId}
                onClick={() =>
                  triggerBrowserDownload(
                    exportDownloadUrl(projectId, { kind: 'segment_txt', segment_id: activeSegmentId })
                  )
                }
                className="btn-ceramic flex w-full items-center justify-center gap-1.5 rounded-xl px-3 py-1.5 text-xs font-medium"
              >
                <Download className="h-3.5 w-3.5 text-blue-600" /> 下载 {activeSegmentId}.txt
              </button>

              <button
                type="button"
                disabled={!projectId}
                onClick={() => triggerBrowserDownload(exportDownloadUrl(projectId, { kind: 'project_bundle_zip' }))}
                className="btn-ceramic flex w-full items-center justify-center gap-1.5 rounded-xl px-3 py-1.5 text-xs font-semibold text-slate-800"
              >
                <Archive className="h-3.5 w-3.5 text-emerald-600" /> 打包下载全剧 (.zip)
              </button>
            </div>
          </div>

          {/* 3. Dedicated 9222 Studio Browser Quick Card */}
          <div className="studio-panel rounded-2xl p-3.5 space-y-2 text-xs">
            <div className="flex items-center justify-between">
              <span className="font-bold text-slate-800">托管登录浏览器</span>
              <span
                className={`rounded-full px-2 py-0.5 font-mono text-[10px] font-semibold ${
                  cdpOnline ? 'bg-emerald-50 text-emerald-700' : 'bg-slate-100 text-slate-500'
                }`}
              >
                {cdpOnline ? `9222在线(${health.chrome_cdp.tab_count})` : '待启动'}
              </span>
            </div>
            <p className="text-[11px] leading-relaxed text-slate-500">
              持久保存 Google、小冰、Higgsfield、Liblib 登录态，免装插件直接托管调用。
            </p>
            <button
              type="button"
              onClick={launchDedicatedChrome}
              className="btn-ceramic flex w-full items-center justify-center gap-1.5 rounded-xl px-3 py-2 text-xs font-semibold text-blue-700"
            >
              <Chrome className="h-3.5 w-3.5 text-blue-600" />
              {cdpOnline ? '聚焦托管浏览器' : '打开托管登录浏览器'}
            </button>
          </div>

          {/* 4. Studio Telemetry */}
          <div className="studio-panel rounded-2xl p-3.5 space-y-1.5 text-xs">
            <div className="font-bold text-slate-800">实时制片遥测</div>
            <div className="space-y-1 font-mono text-[11px] text-slate-600">
              <div className="flex justify-between">
                <span>0-Token 省词</span>
                <span className="font-bold text-blue-700">
                  {((projectDetail?.token_ledger?.estimated_saved_tokens || 0) / 10000).toFixed(1)} 万
                </span>
              </div>
              <div className="flex justify-between">
                <span>闸门 2 过审</span>
                <span className="font-semibold text-emerald-700">
                  {(currentProject?.gate2_approved_segments || []).length} 段
                </span>
              </div>
              <div className="flex items-center gap-1 pt-1 text-[10px] text-slate-400">
                <CheckCircle2 className="h-3 w-3 text-emerald-600" />
                <span>ZX Studio · 蓝白渐变导演版</span>
              </div>
            </div>
          </div>
        </aside>
      </div>

      {/* Quick Create Project Modal */}
      {newProjOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/35 p-4 backdrop-blur-sm">
          <form onSubmit={handleQuickCreateProject} className="studio-panel w-full max-w-md rounded-2xl p-5 space-y-3.5">
            <div className="text-sm font-bold text-slate-900">新建短剧制作项目</div>
            <input
              required
              autoFocus
              value={newProjName}
              onChange={(e) => setNewProjName(e.target.value)}
              placeholder="输入剧名（如：雾夜玫瑰 / 契约千金第1季）"
              className="input-ceramic w-full rounded-xl px-3 py-2 text-xs"
            />
            <div className="flex justify-end gap-2 text-xs">
              <button
                type="button"
                onClick={() => setNewProjOpen(false)}
                className="btn-ceramic rounded-xl px-3.5 py-2"
              >
                取消
              </button>
              <button
                type="submit"
                disabled={creatingProj}
                className="btn-sapphire rounded-xl px-4 py-2 font-semibold"
              >
                {creatingProj ? '创建中...' : '立即创建并切换'}
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Theme Color Customizer Modal */}
      <ThemeCustomizer
        open={themeOpen}
        theme={uiTheme}
        onChange={setUiTheme}
        canSaveProfile={Boolean(currentUser)}
        onSaveToProfile={saveThemeToAccount}
        onClose={() => setThemeOpen(false)}
      />

      {/* Account & Google Sign-In Modal */}
      <AccountModal
        open={accountModalOpen}
        onClose={() => setAccountModalOpen(false)}
        user={currentUser}
        googleBridge={googleBridge}
        authSummary={authSummary}
        uiTheme={uiTheme}
        onAuthChanged={(nextUser) => {
          setCurrentUser(nextUser)
          if (nextUser?.ui_theme && Object.keys(nextUser.ui_theme).length > 0) {
            setUiTheme((prev) => ({ ...prev, ...nextUser.ui_theme }))
          }
          loadAuthMe()
        }}
      />

      {/* Public Mode BYOK Gemini API Key Modal */}
      {byokOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4 backdrop-blur-sm">
          <form onSubmit={saveByokKey} className="studio-panel w-full max-w-md space-y-4 rounded-2xl p-6">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2 text-sm font-bold text-slate-900">
                <KeyRound className="h-4 w-4 text-blue-600" /> 自带 Gemini API Key (BYOK)
              </div>
              <span className="rounded-full border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-[10px] font-semibold text-emerald-700">
                仅存当前浏览器会话
              </span>
            </div>
            <p className="text-xs leading-relaxed text-slate-600">
              填入你自己的 Google AI Studio Gemini API Key，即可在公网版中直接调用 <strong>Gemini 4 写稿/复查</strong>、<strong>Gemini 生图</strong> 与 <strong>Gemini 3.8 TTS 多角色对白试听</strong>。密钥仅保存在当前浏览器 <code>sessionStorage</code>，绝不写入服务器磁盘；留空则自动使用免费模拟推理体验。
            </p>
            <input
              type="password"
              autoFocus
              value={byokInput}
              onChange={(e) => setByokInput(e.target.value)}
              placeholder="AIzaSy...（留空并保存即清除）"
              className="input-ceramic w-full rounded-xl px-3 py-2 font-mono text-xs"
            />
            <div className="flex items-center justify-between gap-2 text-xs">
              <a
                href="https://aistudio.google.com/apikey"
                target="_blank"
                rel="noopener noreferrer"
                className="text-blue-600 hover:underline"
              >
                获取免费 Gemini API Key ↗
              </a>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => setByokOpen(false)}
                  className="btn-ceramic rounded-xl px-3.5 py-1.5"
                >
                  取消
                </button>
                <button type="submit" className="btn-sapphire rounded-xl px-4 py-1.5 font-semibold">
                  保存并启用
                </button>
              </div>
            </div>
          </form>
        </div>
      )}

      {/* LAN PIN Unlock Modal */}
      {pinModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4 backdrop-blur-sm">
          <form onSubmit={submitPin} className="studio-panel w-full max-w-sm space-y-4 rounded-2xl p-6">
            <div className="flex items-center gap-2 text-sm font-semibold text-slate-900">
              <KeyRound className="h-4 w-4 text-blue-600" /> 局域网访问验证 ({lanHost})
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
