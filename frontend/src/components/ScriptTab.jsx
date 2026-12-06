import React, { useEffect, useRef, useState } from 'react'
import {
  Play,
  FileText,
  Layers,
  CheckCircle2,
  AlertTriangle,
  GitMerge,
  Scissors,
  Plus,
  Save,
  FolderPlus,
  Rocket,
  Clock,
  Upload,
  Download,
  Square,
  Loader2,
  FileDown,
} from 'lucide-react'
import { api, apiUpload, exportDownloadUrl, streamSse, triggerBrowserDownload } from '../api'

export default function ScriptTab({
  projectId,
  projectDetail,
  desktopHelperRoot,
  selectedAnalysisScope,
  onSelectAnalysisScope,
  onProjectCreated,
  onRefresh,
  onLaunchToPrompts,
}) {
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(false)
  const [maxWords, setMaxWords] = useState(72)
  const [epStart, setEpStart] = useState(1)
  const [epEnd, setEpEnd] = useState(9)
  const [selectedEp, setSelectedEp] = useState(null)
  const [statusMsg, setStatusMsg] = useState('')
  const [errorMsg, setErrorMsg] = useState('')
  const [showCreate, setShowCreate] = useState(false)
  const [pipelineMode, setPipelineMode] = useState('parallel_fast')
  const [launching, setLaunching] = useState(false)

  // Script upload & Director Analysis streaming state
  const fileInputRef = useRef(null)
  const abortRef = useRef(null)
  const [uploadingScript, setUploadingScript] = useState(false)
  const [analyses, setAnalyses] = useState([])
  const [analysisScope, setAnalysisScope] = useState(selectedAnalysisScope || 'EP01')
  const [analysisInstr, setAnalysisInstr] = useState('')
  const [analysisContent, setAnalysisContent] = useState('')
  const [analysisPath, setAnalysisPath] = useState('')
  const [analysisStreaming, setAnalysisStreaming] = useState(false)
  const [streamMeta, setStreamMeta] = useState(null)
  const [subMode, setSubMode] = useState('analysis_and_plan') // analysis_and_plan | plan_only

  const [form, setForm] = useState({
    name: '',
    script_path: '',
    novel_id: '',
    scene_table_url: '',
    cast_table_url: '',
    prop_table_url: '',
    ep_start: 1,
    ep_end: 9,
    use_desktop_helper: true,
  })

  const project = projectDetail?.project
  const segmentsCount = (projectDetail?.segments || []).length
  const assetsSummary = projectDetail?.assets_summary || {
    flagged_count: 0,
    local_scenes_count: 0,
    local_props_count: 0,
  }

  async function loadSegmentationAndAnalyses() {
    if (!projectId) return
    const [segRes, anaRes] = await Promise.all([
      api(`/api/projects/${projectId}/segmentation`).catch(() => ({ segmentation: null })),
      api(`/api/projects/${projectId}/analyses`).catch(() => ({ analyses: [] })),
    ])
    if (segRes?.segmentation) {
      setData(segRes.segmentation)
      if (segRes.segmentation.max_words_per_segment) {
        setMaxWords(segRes.segmentation.max_words_per_segment)
      }
      if (segRes.segmentation.episodes?.length && !selectedEp) {
        setSelectedEp(segRes.segmentation.episodes[0].episode)
      }
    } else {
      setData(null)
    }
    const anaList = anaRes?.analyses || []
    setAnalyses(anaList)
    if (anaList.length > 0 && !analysisContent) {
      openAnalysisDoc(anaList[0].path, anaList[0].scope)
    }
  }

  useEffect(() => {
    setAnalysisContent('')
    setAnalysisPath('')
    loadSegmentationAndAnalyses()
  }, [projectId])

  useEffect(() => {
    if (selectedAnalysisScope) {
      setAnalysisScope(selectedAnalysisScope)
      const hit = analyses.find((a) => a.scope === selectedAnalysisScope)
      if (hit) openAnalysisDoc(hit.path, hit.scope)
    }
  }, [selectedAnalysisScope])

  async function openAnalysisDoc(path, scopeLabel = '') {
    if (!projectId || !path) return
    try {
      const res = await api(`/api/projects/${projectId}/analyses/content?path=${encodeURIComponent(path)}`)
      setAnalysisContent(res.content || '')
      setAnalysisPath(res.path || path)
      if (scopeLabel) setAnalysisScope(scopeLabel)
    } catch (err) {
      setErrorMsg(`读取导演分析失败：${err.message}`)
    }
  }

  async function saveAnalysisEdits() {
    if (!projectId || !analysisPath) return
    try {
      await api(`/api/projects/${projectId}/analyses/content`, {
        method: 'PUT',
        body: JSON.stringify({ path: analysisPath, content: analysisContent }),
      })
      setStatusMsg('导演分析文档修改已保存')
    } catch (err) {
      setErrorMsg(`保存失败：${err.message}`)
    }
  }

  async function handleScriptFileUpload(file) {
    if (!file || !projectId) return
    setUploadingScript(true)
    setErrorMsg('')
    setStatusMsg('')
    try {
      const fd = new FormData()
      fd.append('file', file)
      fd.append('auto_parse', 'true')
      fd.append('max_words', String(maxWords))
      const res = await apiUpload(`/api/projects/${projectId}/upload/script`, fd)
      if (res.segmentation) {
        setData(res.segmentation)
        if (res.segmentation.episodes?.length) {
          setSelectedEp(res.segmentation.episodes[0].episode)
        }
      }
      setStatusMsg(
        `已成功导入剧本「${file.name}」（${res.char_count.toLocaleString()} 字）并完成 0-Token 自动拆段！`
      )
      onRefresh?.()
    } catch (err) {
      setErrorMsg(`剧本上传失败：${err.message}`)
    } finally {
      setUploadingScript(false)
    }
  }

  async function runStreamAnalysis() {
    if (!projectId) return
    setAnalysisStreaming(true)
    setErrorMsg('')
    setStatusMsg('')
    setAnalysisContent('')
    setStreamMeta({ stage: 'starting', chars: 0, elapsed: 0, message: '正在启动流式导演分析...' })
    const ctrl = new AbortController()
    abortRef.current = ctrl
    try {
      const finalRes = await streamSse(
        `/api/projects/${projectId}/stream/analyze-script`,
        { scope: analysisScope, extra_instructions: analysisInstr },
        {
          signal: ctrl.signal,
          onEvent: (ev) => {
            if (ev.event === 'status') {
              setStreamMeta((prev) => ({ ...prev, stage: ev.stage, message: ev.message, model: ev.model }))
            } else if (ev.event === 'delta') {
              setAnalysisContent((prev) => prev + (ev.delta || ''))
              setStreamMeta((prev) => ({
                ...prev,
                stage: 'streaming',
                chars: ev.chars || 0,
                elapsed: ev.elapsed_seconds || 0,
                message: `正在实时输出导演分析文档...`,
              }))
            }
          },
        }
      )
      if (finalRes) {
        setAnalysisContent(finalRes.content || '')
        setAnalysisPath(finalRes.path || '')
        setStatusMsg(`导演分析 (${finalRes.scope}) 已生成并落盘：${finalRes.filename}，可一键下载 Word (.docx) 或 Markdown。`)
      }
      const anaRes = await api(`/api/projects/${projectId}/analyses`).catch(() => ({ analyses: [] }))
      setAnalyses(anaRes.analyses || [])
      onRefresh?.()
    } catch (err) {
      if (err.name === 'AbortError') {
        setStatusMsg('已手动停止导演分析流式输出')
      } else {
        setErrorMsg(`导演分析生成失败：${err.message}`)
      }
    } finally {
      setAnalysisStreaming(false)
      abortRef.current = null
    }
  }

  function stopStreamAnalysis() {
    abortRef.current?.abort()
  }

  async function handleCreateProject(e) {
    e.preventDefault()
    setLoading(true)
    setErrorMsg('')
    setStatusMsg('')
    try {
      const res = await api('/api/projects', {
        method: 'POST',
        body: JSON.stringify({
          name: form.name,
          script_path: form.script_path,
          novel_id: form.novel_id,
          scene_table_url: form.scene_table_url,
          cast_table_url: form.cast_table_url,
          prop_table_url: form.prop_table_url,
          episode_range: [Number(form.ep_start), Number(form.ep_end)],
          use_desktop_helper: Boolean(form.use_desktop_helper),
        }),
      })
      setShowCreate(false)
      setStatusMsg(`新剧目「${res.project.name}」已建档：${res.project.root_dir}（可直接在下方拖入剧本文件）`)
      onProjectCreated?.(res.project)
    } catch (err) {
      setErrorMsg(`建剧失败：${err.message}`)
    } finally {
      setLoading(false)
    }
  }

  async function runParse() {
    setLoading(true)
    setErrorMsg('')
    setStatusMsg('')
    try {
      const res = await api(`/api/projects/${projectId}/parse-script`, {
        method: 'POST',
        body: JSON.stringify({
          max_words: Number(maxWords),
          ep_start: Number(epStart),
          ep_end: Number(epEnd),
          save: true,
        }),
      })
      setData(res.segmentation)
      if (res.segmentation?.episodes?.length) {
        setSelectedEp(res.segmentation.episodes[0].episode)
      }
      const overCount = (res.segmentation?.episodes_exceeding_4 || []).length
      setStatusMsg(
        `0-Token 控本拆段完成（≤${maxWords} 词/段）：共生成 ${res.saved?.dialogue_files_count || 0} 份原声冻结清单` +
          (overCount > 0 ? `；其中 ${overCount} 集超出 4 段，请在下方卡片辨别合并或确认。` : '；全部剧集均控制在 3–4 段以内。')
      )
      onRefresh?.()
    } catch (err) {
      setErrorMsg(`切段失败：${err.message}`)
    } finally {
      setLoading(false)
    }
  }

  async function mergeSegments(episodeCode, segIndex) {
    setLoading(true)
    try {
      const res = await api(`/api/projects/${projectId}/segmentation/merge`, {
        method: 'POST',
        body: JSON.stringify({ episode: episodeCode, seg_index: segIndex }),
      })
      setData(res.segmentation)
      setStatusMsg(`已合并 ${episodeCode} 相邻两段并同步更新原声清单（当前 ${res.episode.segments.length} 段）`)
      onRefresh?.()
    } catch (err) {
      setErrorMsg(`合并失败：${err.message}`)
    } finally {
      setLoading(false)
    }
  }

  async function splitAtDialogue(episodeCode, segIndex, dlgIdx) {
    setLoading(true)
    try {
      const res = await api(`/api/projects/${projectId}/segmentation/split`, {
        method: 'POST',
        body: JSON.stringify({ episode: episodeCode, seg_index: segIndex, split_after_dialogue_idx: dlgIdx }),
      })
      setData(res.segmentation)
      setStatusMsg(`已在第 ${dlgIdx + 1} 句后拆开分段（当前 ${res.episode.segments.length} 段）`)
      onRefresh?.()
    } catch (err) {
      setErrorMsg(`拆分失败：${err.message}`)
    } finally {
      setLoading(false)
    }
  }

  async function confirmPlan(episodeCode, confirmed = true) {
    setLoading(true)
    try {
      const res = await api(`/api/projects/${projectId}/segmentation/confirm`, {
        method: 'POST',
        body: JSON.stringify({ episode: episodeCode, confirmed }),
      })
      setData(res.segmentation)
      setStatusMsg(confirmed ? `${episodeCode} 分段规划已确认，可直接启动并发写稿` : `已取消 ${episodeCode} 确认标记`)
      onRefresh?.()
    } catch (err) {
      setErrorMsg(`确认失败：${err.message}`)
    } finally {
      setLoading(false)
    }
  }

  async function launchEpisodePipeline(ep) {
    if (!ep?.segments?.length) return
    setLaunching(true)
    try {
      const segIds = ep.segments.map((s) => s.segment_id)
      await api(`/api/projects/${projectId}/pipeline/start`, {
        method: 'POST',
        body: JSON.stringify({
          segment_ids: segIds,
          episode: ep.episode,
          mode: pipelineMode,
          auto_review: true,
          auto_repair: true,
          auto_compile: true,
        }),
      })
      setStatusMsg(`已启动 ${ep.episode}（${segIds.join(', ')}）非阻塞流式写稿与 A05 审查流水线`)
      onLaunchToPrompts?.(segIds[0])
    } catch (err) {
      setErrorMsg(`启动流水线失败：${err.message}`)
    } finally {
      setLaunching(false)
    }
  }

  const episodes = data?.episodes || []
  const currentEp = episodes.find((e) => e.episode === selectedEp) || episodes[0]
  const totalPlannedSegments = episodes.reduce((acc, ep) => acc + (ep.segments?.length || 0), 0)
  const over4Episodes = episodes.filter((e) => e.exceeds_standard_4 || (e.segments?.length || 0) > 4)

  return (
    <div className="space-y-4">
      {/* Top Project Header + Drag-and-Drop Script Import */}
      <div className="studio-panel rounded-2xl p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <span className="rounded-md border border-blue-200 bg-blue-50 px-2 py-0.5 font-mono text-[10px] font-semibold text-blue-700">
                {project?.is_helper_workspace ? '标准归档目录' : '剧目工作目录'}
              </span>
              <h2 className="text-base font-semibold text-slate-900">{project?.name || '未选择剧目'}</h2>
              <span className="font-mono text-[11px] text-slate-500">
                规划 {totalPlannedSegments} 段 · 已成稿 {segmentsCount} 段 · 本地资产图 {(assetsSummary.local_scenes_count || 0) + (assetsSummary.local_props_count || 0)} 张
              </span>
            </div>
            <p className="mt-1 truncate font-mono text-[11px] text-slate-500">
              原剧本：{project?.script_path || '尚未导入（可直接点击右侧按钮上传 .md / .txt / .docx）'}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <input
              ref={fileInputRef}
              type="file"
              accept=".md,.txt,.docx,.pdf,.markdown"
              className="hidden"
              onChange={(e) => {
                const f = e.target.files?.[0]
                if (f) handleScriptFileUpload(f)
                e.target.value = ''
              }}
            />
            <button
              type="button"
              disabled={uploadingScript || !projectId}
              onClick={() => fileInputRef.current?.click()}
              className="btn-ceramic flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-medium"
            >
              {uploadingScript ? <Loader2 className="h-3.5 w-3.5 animate-spin text-blue-600" /> : <Upload className="h-3.5 w-3.5 text-blue-600" />}
              {uploadingScript ? '导入解析中...' : '上传剧本 (.md / .docx / .pdf / .txt)'}
            </button>
            <button
              type="button"
              onClick={() => setShowCreate(!showCreate)}
              className="btn-sapphire flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-medium"
            >
              <FolderPlus className="h-3.5 w-3.5" />
              {showCreate ? '收起新建表单' : '新建制片项目'}
            </button>
          </div>
        </div>

        {/* Drag-and-drop strip when script_path is missing */}
        {!project?.script_path && projectId && (
          <div
            onDragOver={(e) => e.preventDefault()}
            onDrop={(e) => {
              e.preventDefault()
              const f = e.dataTransfer?.files?.[0]
              if (f) handleScriptFileUpload(f)
            }}
            onClick={() => fileInputRef.current?.click()}
            className="surface-recessed cursor-pointer rounded-xl border-dashed p-5 text-center transition hover:border-blue-400"
          >
            <Upload className="mx-auto h-5 w-5 text-blue-600" />
            <div className="mt-1.5 text-xs font-medium text-slate-800">
              将原剧本文件（.md / .docx / .txt）直接拖入此处，或点击从电脑选择
            </div>
            <div className="mt-0.5 text-[11px] text-slate-500">
              系统将自动存入 <span className="font-mono">01_原剧本/</span> 并完成 0-Token 分集拆段与英文原声冻结
            </div>
          </div>
        )}
      </div>

      {/* Create New Project Drawer */}
      {showCreate && (
        <form onSubmit={handleCreateProject} className="studio-panel rounded-2xl p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="flex items-center gap-1.5 text-sm font-semibold text-slate-900">
                <Plus className="h-4 w-4 text-blue-600" /> 新建短剧制片项目
              </h3>
              <p className="mt-0.5 text-xs text-slate-500">
                自动在 <span className="font-mono text-blue-700">{desktopHelperRoot || '~/Desktop/短剧制片工作区'}</span> 创建 <span className="font-mono">01_原剧本 ~ 07_独立审查报告</span> 标准目录；创建后可直接网页上传剧本与资产图。
              </p>
            </div>
            <label className="flex items-center gap-2 rounded-lg border border-blue-200 bg-blue-50/70 px-3 py-1.5 text-xs font-medium text-blue-800">
              <input
                type="checkbox"
                checked={form.use_desktop_helper}
                onChange={(e) => setForm({ ...form, use_desktop_helper: e.target.checked })}
              />
              使用标准桌面工作区目录
            </label>
          </div>
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            <input required placeholder="剧目名称（如 My_Secret_Mogul）" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} className="input-ceramic rounded-lg px-3 py-2 text-xs" />
            <input placeholder="小冰剧目 IP（feishu_xxx，可后补）" value={form.novel_id} onChange={(e) => setForm({ ...form, novel_id: e.target.value })} className="input-ceramic rounded-lg px-3 py-2 text-xs" />
            <input placeholder="可选：已有剧本本地路径（留空则建档后直接网页上传）" value={form.script_path} onChange={(e) => setForm({ ...form, script_path: e.target.value })} className="input-ceramic rounded-lg px-3 py-2 font-mono text-xs md:col-span-2" />
            <input placeholder="飞书场景表链接（可后补）" value={form.scene_table_url} onChange={(e) => setForm({ ...form, scene_table_url: e.target.value })} className="input-ceramic rounded-lg px-3 py-2 text-xs" />
            <input placeholder="飞书人设表链接（可后补）" value={form.cast_table_url} onChange={(e) => setForm({ ...form, cast_table_url: e.target.value })} className="input-ceramic rounded-lg px-3 py-2 text-xs" />
            <input placeholder="小冰道具库链接（可后补）" value={form.prop_table_url} onChange={(e) => setForm({ ...form, prop_table_url: e.target.value })} className="input-ceramic rounded-lg px-3 py-2 text-xs" />
            <div className="flex items-center gap-2 text-xs text-slate-600">
              <span>制作集数</span>
              <input type="number" min="1" value={form.ep_start} onChange={(e) => setForm({ ...form, ep_start: e.target.value })} className="input-ceramic w-16 rounded-lg px-2 py-1.5 font-mono" />
              <span>至</span>
              <input type="number" min="1" value={form.ep_end} onChange={(e) => setForm({ ...form, ep_end: e.target.value })} className="input-ceramic w-16 rounded-lg px-2 py-1.5 font-mono" />
            </div>
          </div>
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setShowCreate(false)} className="btn-ceramic rounded-lg px-3.5 py-1.5 text-xs">取消</button>
            <button disabled={loading} type="submit" className="btn-sapphire flex items-center gap-1.5 rounded-lg px-4 py-1.5 text-xs font-medium">
              <Save className="h-3.5 w-3.5" /> 确认创建项目
            </button>
          </div>
        </form>
      )}

      {statusMsg && (
        <div className="flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-xs text-emerald-800">
          <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" /> {statusMsg}
        </div>
      )}
      {errorMsg && (
        <div className="flex items-center gap-2 rounded-xl border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs text-rose-800">
          <AlertTriangle className="h-4 w-4 shrink-0 text-rose-600" /> {errorMsg}
        </div>
      )}

      {/* Sub-mode Toggle: Director Analysis + Segmentation */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-1.5 rounded-xl border border-slate-200/80 bg-white/80 p-1 text-xs">
          <button
            type="button"
            onClick={() => setSubMode('analysis_and_plan')}
            className={`rounded-lg px-3 py-1.5 font-medium transition ${
              subMode === 'analysis_and_plan' ? 'bg-blue-600 text-white shadow-sm' : 'text-slate-600 hover:text-slate-900'
            }`}
          >
            全剧 / 单集导演分析台（实时流式输出）
          </button>
          <button
            type="button"
            onClick={() => setSubMode('plan_only')}
            className={`rounded-lg px-3 py-1.5 font-medium transition ${
              subMode === 'plan_only' ? 'bg-blue-600 text-white shadow-sm' : 'text-slate-600 hover:text-slate-900'
            }`}
          >
            闸门 0 · 3–4 段控本拆段台 ({totalPlannedSegments} 段{over4Episodes.length > 0 ? ` · ${over4Episodes.length}集待辨别` : ''})
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          <label className="flex items-center gap-1.5 text-slate-600">
            单段词数上限
            <input type="number" min="40" max="110" value={maxWords} onChange={(e) => setMaxWords(e.target.value)} className="input-ceramic w-16 rounded-lg px-2 py-1 font-mono text-blue-700" />
          </label>
          <label className="flex items-center gap-1 text-slate-600">
            集数
            <input type="number" min="1" value={epStart} onChange={(e) => setEpStart(e.target.value)} className="input-ceramic w-14 rounded-lg px-2 py-1 font-mono" />
            <span>–</span>
            <input type="number" min="1" value={epEnd} onChange={(e) => setEpEnd(e.target.value)} className="input-ceramic w-14 rounded-lg px-2 py-1 font-mono" />
          </label>
          <button
            type="button"
            disabled={loading || !projectId}
            onClick={runParse}
            className="btn-ceramic flex items-center gap-1.5 rounded-xl px-3.5 py-1.5 text-xs font-medium"
          >
            <Scissors className="h-3.5 w-3.5 text-blue-600" />
            {loading ? '拆段中...' : '0-Token 重新拆段'}
          </button>
        </div>
      </div>

      {/* PANEL A: Real-Time Streaming Series / Episode Director Analysis */}
      {subMode === 'analysis_and_plan' && (
        <div className="studio-panel rounded-2xl p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 pb-3.5">
            <div>
              <h3 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
                <FileText className="h-4 w-4 text-blue-600" /> 全剧与分集导演分析生成（实时流式逐字输出 · 一键导出 Word / MD）
              </h3>
              <p className="mt-0.5 text-xs text-slate-500">
                调用你的短剧导演与剧作研究知识库，实时流式输出核心戏剧钩子、角色造型表、空间轴线与分集镜头方案，告别黑盒干等。
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {projectId && analysisContent && (
                <>
                  <button
                    type="button"
                    onClick={() =>
                      triggerBrowserDownload(
                        exportDownloadUrl(projectId, { kind: 'analysis_docx', episode: analysisScope })
                      )
                    }
                    className="btn-ceramic flex items-center gap-1.5 rounded-xl px-3 py-1.5 text-xs font-medium"
                  >
                    <FileDown className="h-3.5 w-3.5 text-blue-600" /> 下载 Word (.docx)
                  </button>
                  <button
                    type="button"
                    onClick={() =>
                      triggerBrowserDownload(
                        exportDownloadUrl(projectId, { kind: 'analysis_md', episode: analysisScope })
                      )
                    }
                    className="btn-ceramic flex items-center gap-1.5 rounded-xl px-3 py-1.5 text-xs font-medium"
                  >
                    <Download className="h-3.5 w-3.5 text-slate-600" /> 下载 .md
                  </button>
                </>
              )}
            </div>
          </div>

          <div className="grid grid-cols-1 gap-3 md:grid-cols-12">
            <div className="md:col-span-3">
              <label className="text-[11px] font-medium text-slate-600">分析范围</label>
              <select
                value={analysisScope}
                onChange={(e) => {
                  setAnalysisScope(e.target.value)
                  onSelectAnalysisScope?.(e.target.value)
                }}
                className="input-ceramic mt-1 w-full rounded-lg px-3 py-2 text-xs font-medium"
              >
                <option value="ALL">全剧统筹总分析 (ALL)</option>
                {(episodes.length > 0
                  ? episodes.map((ep) => ep.episode)
                  : ['EP01', 'EP02', 'EP03', 'EP04', 'EP05', 'EP06', 'EP07', 'EP08', 'EP09']
                ).map((epCode) => (
                  <option key={epCode} value={epCode}>{epCode} 单集深度导演分析</option>
                ))}
              </select>
            </div>
            <div className="md:col-span-6">
              <label className="text-[11px] font-medium text-slate-600">附加导演要求（可选）</label>
              <input
                placeholder="例如：重点拆解第1集试镜室180°轴线、人物眼神反打和道具状态机..."
                value={analysisInstr}
                onChange={(e) => setAnalysisInstr(e.target.value)}
                className="input-ceramic mt-1 w-full rounded-lg px-3 py-2 text-xs"
              />
            </div>
            <div className="flex items-end gap-2 md:col-span-3">
              {analysisStreaming ? (
                <button
                  type="button"
                  onClick={stopStreamAnalysis}
                  className="flex w-full items-center justify-center gap-1.5 rounded-xl bg-rose-600 px-4 py-2 text-xs font-medium text-white hover:bg-rose-500"
                >
                  <Square className="h-3.5 w-3.5" /> 停止输出
                </button>
              ) : (
                <button
                  type="button"
                  disabled={!projectId}
                  onClick={runStreamAnalysis}
                  className="btn-sapphire flex w-full items-center justify-center gap-1.5 rounded-xl px-4 py-2 text-xs font-medium"
                >
                  <Play className="h-3.5 w-3.5" /> 流式生成导演分析
                </button>
              )}
            </div>
          </div>

          {/* Existing saved analysis pills */}
          {analyses.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
              <span className="text-slate-500">已落盘分析报告：</span>
              {analyses.map((a) => (
                <button
                  key={a.path}
                  type="button"
                  onClick={() => openAnalysisDoc(a.path, a.scope)}
                  className={`rounded-lg border px-2.5 py-1 font-mono transition ${
                    analysisPath === a.path
                      ? 'border-blue-300 bg-blue-50 font-semibold text-blue-700'
                      : 'border-slate-200 bg-white text-slate-600 hover:border-blue-200'
                  }`}
                >
                  {a.filename}
                </button>
              ))}
            </div>
          )}

          {/* Live Stream Progress Banner */}
          {analysisStreaming && streamMeta && (
            <div className="flex items-center justify-between rounded-xl border border-blue-200 bg-blue-50/80 px-3.5 py-2 text-xs text-blue-800">
              <span className="flex items-center gap-2 font-medium">
                <Loader2 className="h-3.5 w-3.5 animate-spin text-blue-600" />
                {streamMeta.message}
              </span>
              <span className="font-mono text-[11px] tabular-nums">
                已输出 {streamMeta.chars || analysisContent.length} 字 · {streamMeta.elapsed || 0}s
              </span>
            </div>
          )}

          {/* Editable / Live-Streamed Document Canvas */}
          {analysisContent ? (
            <div className="space-y-2">
              <textarea
                rows={16}
                value={analysisContent}
                onChange={(e) => setAnalysisContent(e.target.value)}
                className="input-ceramic w-full rounded-xl p-4 font-mono text-xs leading-relaxed text-slate-800"
              />
              {analysisPath && !analysisStreaming && (
                <div className="flex items-center justify-between text-[11px] text-slate-500">
                  <span className="truncate font-mono">文件位置：{analysisPath}</span>
                  <button
                    type="button"
                    onClick={saveAnalysisEdits}
                    className="btn-ceramic flex items-center gap-1 rounded-lg px-3 py-1.5 text-xs font-medium"
                  >
                    <Save className="h-3.5 w-3.5 text-blue-600" /> 保存文档修改
                  </button>
                </div>
              )}
            </div>
          ) : (
            <div className="surface-recessed rounded-xl p-8 text-center text-xs text-slate-500">
              选择上方集数并点击「流式生成导演分析」，即可在此处实时观看全剧/单集导演分析逐字生成，并一键导出为 Word (.docx) 或 Markdown 文档。
            </div>
          )}
        </div>
      )}

      {/* PANEL B: Gate 0 Segment Planning Cards */}
      {(subMode === 'plan_only' || episodes.length > 0) && episodes.length > 0 && (
        <div className="studio-panel rounded-2xl p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 pb-3.5">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-xs font-semibold text-slate-700">选择分集：</span>
              {episodes.map((ep) => {
                const active = currentEp?.episode === ep.episode
                const segLen = ep.segments?.length || 0
                const over4 = ep.exceeds_standard_4 || segLen > 4
                return (
                  <button
                    key={ep.episode}
                    type="button"
                    onClick={() => setSelectedEp(ep.episode)}
                    className={`rounded-lg border px-2.5 py-1 font-mono text-xs transition ${
                      active
                        ? 'border-blue-600 bg-blue-600 font-semibold text-white shadow-sm'
                        : over4
                        ? 'border-amber-300 bg-amber-50 text-amber-800 hover:border-amber-400'
                        : 'border-slate-200 bg-white text-slate-700 hover:border-blue-300'
                    }`}
                  >
                    {ep.episode} ({segLen}段)
                  </button>
                )
              })}
            </div>

            {currentEp && (
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  disabled={loading}
                  onClick={() => confirmPlan(currentEp.episode, !currentEp.confirmed)}
                  className={`flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-medium transition ${
                    currentEp.confirmed
                      ? 'border-emerald-300 bg-emerald-50 text-emerald-800'
                      : 'btn-ceramic'
                  }`}
                >
                  <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" />
                  {currentEp.confirmed ? '本集分段已确认' : '确认本集分段'}
                </button>
                <select
                  value={pipelineMode}
                  onChange={(e) => setPipelineMode(e.target.value)}
                  className="input-ceramic rounded-xl px-2.5 py-1.5 text-xs"
                >
                  <option value="parallel_fast">全并发极速</option>
                  <option value="rolling_chain">接力并发（承接上段末态）</option>
                </select>
                <button
                  type="button"
                  disabled={launching}
                  onClick={() => launchEpisodePipeline(currentEp)}
                  className="btn-sapphire flex items-center gap-1.5 rounded-xl px-3.5 py-1.5 text-xs font-medium"
                >
                  <Rocket className="h-3.5 w-3.5" />
                  {launching ? '启动中...' : `一键并发写 ${currentEp.episode} 全部段落`}
                </button>
              </div>
            )}
          </div>

          {currentEp && (currentEp.exceeds_standard_4 || (currentEp.segments?.length || 0) > 4) && (
            <div className="flex items-start gap-2.5 rounded-xl border border-amber-300 bg-amber-50/90 p-3 text-xs text-amber-900">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
              <div>
                <div className="font-semibold">超出标准 3–4 段控本目标 — 可直接合并相邻短段或确认保留</div>
                <div className="mt-0.5 text-amber-800/90">{currentEp.review_reason}</div>
              </div>
            </div>
          )}

          {currentEp && (
            <div className="space-y-2.5">
              {(currentEp.segments || []).map((seg, idx) => {
                const speechSec = seg.estimated_speech_seconds ?? Number((seg.english_words / 3.0).toFixed(1))
                const bufferSec = seg.reaction_buffer_seconds ?? Math.max(0, Number((30 - speechSec).toFixed(1)))
                const speechPct = Math.min(100, Math.round((speechSec / 30) * 100))
                return (
                  <React.Fragment key={seg.segment_id}>
                    <div className="studio-card rounded-xl p-3.5 space-y-2.5">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="rounded-md bg-blue-50 px-2.5 py-0.5 font-mono text-xs font-bold text-blue-700">
                            {seg.segment_id}
                          </span>
                          <span className="rounded bg-slate-100 px-2 py-0.5 text-[11px] text-slate-600">
                            场 {(seg.scene_ids || []).join(', ') || '无'}
                          </span>
                          {(seg.speakers || []).length > 0 && (
                            <span className="text-[11px] text-slate-600">
                              角色：{seg.speakers.join(' / ')}
                            </span>
                          )}
                        </div>
                        <div className="flex items-center gap-2 font-mono text-[11px]">
                          <span className="flex items-center gap-1 text-slate-500">
                            <Clock className="h-3 w-3 text-blue-600" /> 人声 ~{speechSec}s / 反应留白 {bufferSec}s
                          </span>
                          <span className={`rounded px-2 py-0.5 font-semibold ${
                            seg.over_budget ? 'bg-rose-50 text-rose-700 border border-rose-200' : 'bg-emerald-50 text-emerald-700 border border-emerald-200'
                          }`}>
                            {seg.english_words} / {maxWords} 词
                          </span>
                          <button
                            type="button"
                            onClick={() => onLaunchToPrompts?.(seg.segment_id)}
                            className="btn-ceramic rounded-md px-2 py-0.5 text-[11px]"
                          >
                            去写此段 →
                          </button>
                        </div>
                      </div>

                      <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-100">
                        <div
                          className={`h-full rounded-full ${seg.over_budget ? 'bg-rose-500' : 'bg-gradient-to-r from-sky-400 to-blue-600'}`}
                          style={{ width: `${speechPct}%` }}
                        />
                      </div>

                      <div className="space-y-1 border-t border-slate-100 pt-2 text-xs">
                        {(seg.frozen_dialogue || []).map((d, dIdx) => (
                          <div key={dIdx} className="group flex items-start justify-between gap-2 rounded px-1.5 py-0.5 hover:bg-slate-50">
                            <div className="font-mono text-[11px] text-slate-700">
                              <span className="font-semibold text-blue-700">&lt;{(d.speakers || []).join('/')}&gt;</span>
                              <span className="text-slate-400"> ({d.type}) </span>
                              <span>{d.text}</span>
                            </div>
                            {dIdx < (seg.frozen_dialogue?.length || 0) - 1 && (
                              <button
                                type="button"
                                onClick={() => splitAtDialogue(currentEp.episode, idx, dIdx)}
                                className="shrink-0 opacity-0 transition group-hover:opacity-100 rounded border border-slate-200 bg-white px-2 py-0.5 text-[10px] text-slate-600 hover:border-blue-300 hover:text-blue-700"
                              >
                                在此句后拆段
                              </button>
                            )}
                          </div>
                        ))}
                      </div>
                    </div>

                    {idx < (currentEp.segments?.length || 0) - 1 && (
                      <div className="flex justify-center">
                        <button
                          type="button"
                          disabled={loading}
                          onClick={() => mergeSegments(currentEp.episode, idx)}
                          className="btn-ceramic flex items-center gap-1.5 rounded-full px-3 py-1 text-[11px] font-medium"
                        >
                          <GitMerge className="h-3 w-3 text-blue-600" /> 合并 {seg.segment_id} 与 {currentEp.segments[idx + 1].segment_id}
                        </button>
                      </div>
                    )}
                  </React.Fragment>
                )
              })}
            </div>
          )}
        </div>
      )}
    </div>
  )
}
