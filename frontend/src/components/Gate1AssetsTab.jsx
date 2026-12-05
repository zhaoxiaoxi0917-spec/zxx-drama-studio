import React, { useEffect, useRef, useState } from 'react'
import {
  AlertTriangle,
  RefreshCw,
  Wand2,
  CheckCircle2,
  Image as ImageIcon,
  Globe,
  Download,
  FolderOpen,
  Send,
  Layers,
  Loader2,
  Upload,
  Chrome,
  Camera,
  Copy,
} from 'lucide-react'
import { api, apiUpload, imageUrl } from '../api'
import CompareSlider from './CompareSlider'

export default function Gate1AssetsTab({ projectId, project, health, onRefresh, onOpenSettings }) {
  const [assets, setAssets] = useState(null)
  const [selected, setSelected] = useState(null)
  const [prompt05, setPrompt05] = useState('')
  const [aspectRatio, setAspectRatio] = useState('9:16')
  const [baseImagePath, setBaseImagePath] = useState('')
  const [extraNotes, setExtraNotes] = useState('')
  const [channel, setChannel] = useState(health?.gemini?.configured ? 'gemini3' : 'xiaoice')
  const [xiaoiceModel, setXiaoiceModel] = useState('gemini-3-pro-image-preview')
  const [generatedRecord, setGeneratedRecord] = useState(null)
  const [xiaoicePageImages, setXiaoicePageImages] = useState([])
  const [downloadEp, setDownloadEp] = useState('')
  const [galleryTab, setGalleryTab] = useState('scenes')
  const [busy, setBusy] = useState(false)
  const [busyLabel, setBusyLabel] = useState('')
  const [msg, setMsg] = useState('')
  const [errMsg, setErrMsg] = useState('')

  const galleryUploadRef = useRef(null)
  const candidateUploadRef = useRef(null)

  async function loadAssets() {
    if (!projectId) return
    const res = await api(`/api/projects/${projectId}/assets`)
    setAssets(res)
    if (!selected && res.flagged?.length) {
      selectFlagged(res.flagged[0], res)
    }
  }

  useEffect(() => {
    loadAssets()
  }, [projectId])

  async function selectFlagged(item, assetsData = assets) {
    setSelected(item)
    setGeneratedRecord(item.manifest?.candidates?.[0] || null)
    setMsg('')
    setErrMsg('')
    const dlRec = assetsData?.download_index?.items?.[item.asset_key]
    const nextBasePath = dlRec?.local_path || ''
    setBaseImagePath(nextBasePath)
    try {
      const p = await api(`/api/projects/${projectId}/assets/prompt-05`, {
        method: 'POST',
        body: JSON.stringify({
          category: item.category,
          name: item.name,
          flag: item.flag || '',
          eps: item.eps || [1],
          base_image_path: nextBasePath,
          extra_notes: extraNotes,
        }),
      })
      setPrompt05(p.prompt)
      setAspectRatio(p.recommended_ratio)
    } catch (err) {
      setErrMsg(err.message)
    }
  }

  async function launchDedicatedChrome() {
    setBusy(true)
    setBusyLabel('chrome9222')
    setErrMsg('')
    setMsg('')
    try {
      const res = await api('/api/cdp/launch-studio-chrome', {
        method: 'POST',
        body: JSON.stringify({ project_id: projectId, port: 9222 }),
      })
      setMsg(res.message)
      onRefresh?.()
    } catch (err) {
      setErrMsg(`启动专属 Chrome 失败：${err.message}`)
    } finally {
      setBusy(false)
      setBusyLabel('')
    }
  }

  async function extractCdp(kind) {
    setBusy(true)
    setBusyLabel(`extract-${kind}`)
    setErrMsg('')
    setMsg('')
    try {
      const res = await api(`/api/projects/${projectId}/assets/extract-cdp`, {
        method: 'POST',
        body: JSON.stringify({ kind }),
      })
      setMsg(`Chrome 极速提表成功 (${kind})：提取 ${res.normalized_count || 0} 项（${res.tab_title}），可点击右侧「一键下载场景与道具图」归档。`)
      await loadAssets()
      onRefresh?.()
    } catch (err) {
      setErrMsg(`提表提示：${err.message}（如未启动工作台专属 9222 浏览器，请先点左上角按钮一键启动）`)
    } finally {
      setBusy(false)
      setBusyLabel('')
    }
  }

  async function downloadAssets(categories = ['scenes', 'props']) {
    setBusy(true)
    setBusyLabel('download')
    setErrMsg('')
    setMsg('')
    try {
      const payload = { categories }
      if (downloadEp.trim()) payload.episode = Number(downloadEp)
      const res = await api(`/api/projects/${projectId}/assets/download`, {
        method: 'POST',
        body: JSON.stringify(payload),
      })
      setMsg(
        `资产下载结算：新下载 ${res.downloaded_count} 张 · 复用 ${res.reused_count} 张 · 无外链跳过 ${res.skipped_count} 项 · 失败 ${res.failed_count} 项`
      )
      await loadAssets()
      onRefresh?.()
    } catch (err) {
      setErrMsg(`下载失败：${err.message}`)
    } finally {
      setBusy(false)
      setBusyLabel('')
    }
  }

  async function handleUploadImage(file, asCandidate = false) {
    if (!file || !projectId) return
    setBusy(true)
    setBusyLabel('upload')
    setErrMsg('')
    setMsg('')
    try {
      const fd = new FormData()
      fd.append('file', file)
      fd.append('category', asCandidate ? (selected?.category || galleryTab) : galleryTab)
      fd.append('asset_name', asCandidate ? (selected?.name || '') : '')
      fd.append('as_candidate_for_key', asCandidate && selected ? selected.asset_key : '')
      const res = await apiUpload(`/api/projects/${projectId}/upload/asset`, fd)
      if (asCandidate && res.candidate_record) {
        setGeneratedRecord(res.candidate_record)
        setMsg(`已上传候选新图「${res.filename}」(${res.width}×${res.height})，可在下方对比滑块核验后点击「采用此图」。`)
      } else {
        setBaseImagePath(res.path)
        setMsg(`已上传图片至 ${res.category}/${res.filename} 并自动设为当前底图！`)
      }
      await loadAssets()
      onRefresh?.()
    } catch (err) {
      setErrMsg(`上传图片失败：${err.message}`)
    } finally {
      setBusy(false)
      setBusyLabel('')
    }
  }

  async function runGemini3() {
    if (!selected) return
    setBusy(true)
    setBusyLabel('gemini3')
    setErrMsg('')
    setMsg('')
    try {
      const res = await api(`/api/projects/${projectId}/assets/generate-gemini3`, {
        method: 'POST',
        body: JSON.stringify({
          asset_key: selected.asset_key,
          name: selected.name,
          prompt: prompt05,
          aspect_ratio: aspectRatio,
          base_image_path: baseImagePath,
        }),
      })
      setGeneratedRecord(res.record)
      setMsg(`Gemini 3 本地生图成功：${res.record.candidate_path} (${res.record.width}×${res.record.height})`)
      await loadAssets()
    } catch (err) {
      setErrMsg(err.message)
    } finally {
      setBusy(false)
      setBusyLabel('')
    }
  }

  async function runXiaoiceT2I() {
    setBusy(true)
    setBusyLabel('xiaoice_t2i')
    setErrMsg('')
    setMsg('')
    try {
      const res = await api(`/api/projects/${projectId}/assets/xiaoice-t2i`, {
        method: 'POST',
        body: JSON.stringify({
          prompt: prompt05,
          aspect_ratio: aspectRatio,
          model: xiaoiceModel,
          base_image_path: baseImagePath,
        }),
      })
      if (res.ok) {
        setMsg('已将图词填入小冰文生图草稿（单张 count=1）。在小冰点击生成出图后，点右侧「回抓小冰结果图到本页」即可直接显示与归档！')
      } else {
        setErrMsg(`小冰连接提示：${res.reason}（图词已同步复制到剪贴板，请先启动专属 9222 Chrome 并扫码登录一次）`)
      }
    } catch (err) {
      setErrMsg(`驱动小冰文生图失败：${err.message}`)
    } finally {
      setBusy(false)
      setBusyLabel('')
    }
  }

  async function captureFromXiaoice(specificUrl = '') {
    const key = selected?.asset_key || `scene::手动回抓_${Date.now()}`
    const name = selected?.name || '小冰回抓资产'
    setBusy(true)
    setBusyLabel('xiaoice_capture')
    setErrMsg('')
    setMsg('')
    try {
      const res = await api(`/api/projects/${projectId}/assets/xiaoice-capture`, {
        method: 'POST',
        body: JSON.stringify({
          asset_key: key,
          name,
          image_url: specificUrl,
          prompt: prompt05,
        }),
      })
      setGeneratedRecord(res.record)
      if (res.available_images?.length) {
        setXiaoicePageImages(res.available_images)
      }
      setMsg(`已成功从小冰页面回抓生成图落盘 (${res.record.width}×${res.record.height})，已在下方预览区展示！`)
      await loadAssets()
      onRefresh?.()
    } catch (err) {
      setErrMsg(`回抓小冰结果图失败：${err.message}`)
    } finally {
      setBusy(false)
      setBusyLabel('')
    }
  }

  async function handleAdopt() {
    if (!selected || !generatedRecord?.candidate_path) return
    setBusy(true)
    try {
      const res = await api(`/api/projects/${projectId}/assets/adopt`, {
        method: 'POST',
        body: JSON.stringify({
          asset_key: selected.asset_key,
          candidate_path: generatedRecord.candidate_path,
          note: '闸门 1 对比验收采用',
        }),
      })
      setMsg(`已采用并升级至 v${res.entry.version}，已同步归档至项目资产目录与 asset_manifest.json`)
      await loadAssets()
      onRefresh?.()
    } catch (err) {
      setErrMsg(`采用失败：${err.message}`)
    } finally {
      setBusy(false)
    }
  }

  async function toggleGate1() {
    if (!project) return
    await api(`/api/projects/${projectId}/state`, {
      method: 'PATCH',
      body: JSON.stringify({ gate1_approved: !project.gate1_approved }),
    })
    onRefresh?.()
  }

  async function openAssetFolder(sub = '') {
    if (!project?.root_dir) return
    const target = sub ? `${project.root_dir}/${sub}` : project.root_dir
    await api('/api/open-in-finder', { method: 'POST', body: JSON.stringify({ path: target }) }).catch(() => {})
  }

  const flagged = assets?.flagged || []
  const localScenes = assets?.local_files?.scenes || []
  const localProps = assets?.local_files?.props || []
  const localCast = assets?.local_files?.cast || []
  const galleryList = galleryTab === 'scenes' ? localScenes : galleryTab === 'props' ? localProps : localCast
  const cdpConnected = Boolean(health?.chrome_cdp?.connected)
  const geminiKeyReady = Boolean(health?.gemini?.configured)

  return (
    <div className="space-y-4">
      {/* Top Bar: Dedicated 9222 Chrome + Feishu/Xiaoice Extract + Download */}
      <div className="studio-panel rounded-2xl p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-sm font-semibold text-slate-900">闸门 1 · 专属浏览器提表、本地图片直传与双通道补图回抓</h2>
              <span className={`rounded-full border px-2.5 py-0.5 font-mono text-[10px] font-semibold ${
                cdpConnected
                  ? 'border-emerald-200 bg-emerald-50 text-emerald-700'
                  : 'border-amber-200 bg-amber-50 text-amber-800'
              }`}>
                {cdpConnected ? `9222 专属浏览器已连接 (${health.chrome_cdp.tab_count}页)` : '9222 专属浏览器未启动'}
              </span>
            </div>
            <p className="mt-0.5 text-xs text-slate-500">
              点击「一键启动工作台专属 Chrome (9222)」可在独立持久化浏览器一次登录飞书与小冰企业微信，永久免弹窗直连提表、下载与生图回抓。
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={busy}
              onClick={launchDedicatedChrome}
              className="btn-sapphire flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-medium"
            >
              {busyLabel === 'chrome9222' ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Chrome className="h-3.5 w-3.5" />}
              {cdpConnected ? '聚焦专属 Chrome (9222)' : '一键启动专属 Chrome (9222)'}
            </button>
            <button
              type="button"
              onClick={toggleGate1}
              className={`flex items-center gap-1.5 rounded-xl border px-3 py-2 text-xs font-medium transition ${
                project?.gate1_approved
                  ? 'border-emerald-300 bg-emerald-50 text-emerald-800'
                  : 'btn-ceramic'
              }`}
            >
              <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" />
              {project?.gate1_approved ? '闸门 1 已放行' : '标记闸门 1 放行'}
            </button>
            <button type="button" onClick={loadAssets} className="btn-ceramic rounded-lg p-2" title="刷新资产">
              <RefreshCw className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 pt-3.5">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-[11px] font-medium text-slate-500">① 网页提表：</span>
            <button type="button" disabled={busy} onClick={() => extractCdp('scenes')} className="btn-ceramic flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs">
              <Globe className="h-3.5 w-3.5 text-blue-600" /> 提飞书场景表
            </button>
            <button type="button" disabled={busy} onClick={() => extractCdp('cast')} className="btn-ceramic flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs">
              <Globe className="h-3.5 w-3.5 text-indigo-600" /> 提飞书人设表
            </button>
            <button type="button" disabled={busy} onClick={() => extractCdp('props')} className="btn-ceramic flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs">
              <Globe className="h-3.5 w-3.5 text-emerald-600" /> 提小冰道具库
            </button>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <span className="text-[11px] font-medium text-slate-500">② 原图归档：</span>
            <input
              type="number"
              min="1"
              placeholder="全部集"
              value={downloadEp}
              onChange={(e) => setDownloadEp(e.target.value)}
              className="input-ceramic w-20 rounded-lg px-2 py-1.5 font-mono text-xs"
            />
            <button
              type="button"
              disabled={busy}
              onClick={() => downloadAssets(['scenes', 'props'])}
              className="btn-ceramic flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium"
            >
              {busyLabel === 'download' ? <Loader2 className="h-3.5 w-3.5 animate-spin text-blue-600" /> : <Download className="h-3.5 w-3.5 text-blue-600" />}
              一键下载场景与道具图
            </button>
            <button
              type="button"
              onClick={() => openAssetFolder('02_场景资产')}
              className="btn-ceramic flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-xs"
            >
              <FolderOpen className="h-3.5 w-3.5 text-slate-600" /> Finder
            </button>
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
          <AlertTriangle className="h-4 w-4 shrink-0 text-rose-600" /> {errMsg}
        </div>
      )}

      {/* Local Gallery + Direct Drag-and-Drop Image Upload */}
      <div
        onDragOver={(e) => e.preventDefault()}
        onDrop={(e) => {
          e.preventDefault()
          const f = e.dataTransfer?.files?.[0]
          if (f) handleUploadImage(f, false)
        }}
        className="studio-panel rounded-2xl p-4 space-y-3"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 text-xs font-semibold text-slate-800">
            <Layers className="h-3.5 w-3.5 text-blue-600" /> 项目本地资产画廊（支持直接拖入图片上传，点击任意图设为改图底图）
          </div>
          <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
            <button type="button" onClick={() => setGalleryTab('scenes')} className={`rounded-lg px-2.5 py-1 font-medium ${galleryTab === 'scenes' ? 'bg-blue-600 text-white' : 'text-slate-600 hover:bg-slate-100'}`}>
              02_场景资产 ({localScenes.length})
            </button>
            <button type="button" onClick={() => setGalleryTab('props')} className={`rounded-lg px-2.5 py-1 font-medium ${galleryTab === 'props' ? 'bg-blue-600 text-white' : 'text-slate-600 hover:bg-slate-100'}`}>
              03_道具资产 ({localProps.length})
            </button>
            <button type="button" onClick={() => setGalleryTab('cast')} className={`rounded-lg px-2.5 py-1 font-medium ${galleryTab === 'cast' ? 'bg-blue-600 text-white' : 'text-slate-600 hover:bg-slate-100'}`}>
              04_人设索引 ({localCast.length})
            </button>
            <input
              ref={galleryUploadRef}
              type="file"
              accept="image/png,image/jpeg,image/webp"
              className="hidden"
              onChange={(e) => {
                const f = e.target.files?.[0]
                if (f) handleUploadImage(f, false)
                e.target.value = ''
              }}
            />
            <button
              type="button"
              disabled={busy || !projectId}
              onClick={() => galleryUploadRef.current?.click()}
              className="btn-ceramic ml-1 flex items-center gap-1 rounded-lg px-2.5 py-1 text-[11px] font-medium"
            >
              <Upload className="h-3 w-3 text-blue-600" /> 上传图片到此目录
            </button>
          </div>
        </div>

        {galleryList.length > 0 ? (
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 md:grid-cols-6">
            {galleryList.map((f) => (
              <button
                key={f.path}
                type="button"
                onClick={() => {
                  setBaseImagePath(f.path)
                  setMsg(`已选作改图参考底图：${f.filename}`)
                }}
                className={`group overflow-hidden rounded-xl border text-left transition ${
                  baseImagePath === f.path ? 'border-blue-600 ring-2 ring-blue-500/25' : 'border-slate-200 bg-white hover:border-blue-300'
                }`}
              >
                <div className="aspect-[9/12] w-full overflow-hidden bg-slate-100">
                  <img src={imageUrl(f.path)} alt={f.filename} className="h-full w-full object-cover transition group-hover:scale-105" />
                </div>
                <div className="truncate px-2 py-1.5 font-mono text-[10px] text-slate-700" title={f.filename}>
                  {f.filename}
                </div>
              </button>
            ))}
          </div>
        ) : (
          <div
            onClick={() => galleryUploadRef.current?.click()}
            className="surface-recessed cursor-pointer rounded-xl border-dashed py-6 text-center text-xs text-slate-500 hover:border-blue-400"
          >
            当前目录暂无图片 — 点击此处上传电脑中的参考图，或在专属 Chrome 提表后一键批量下载
          </div>
        )}
      </div>

      {/* Flagged Items + Dual-Channel Image Gen / Pullback / Upload */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <div className="space-y-2 lg:col-span-5">
          <div className="text-xs font-semibold text-slate-600">待确认缺图 / 标黄风险项（共 {flagged.length} 项）</div>
          {flagged.map((item) => {
            const active = selected?.asset_key === item.asset_key
            const adopted = item.manifest?.status === 'adopted'
            return (
              <button
                key={item.asset_key}
                type="button"
                onClick={() => selectFlagged(item)}
                className={`w-full rounded-xl border p-3.5 text-left transition ${
                  active
                    ? 'border-blue-500 bg-blue-50/60 shadow-sm'
                    : 'border-slate-200 bg-white hover:border-blue-300'
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className={`rounded px-2 py-0.5 text-[10px] font-semibold ${
                    adopted
                      ? 'bg-emerald-50 text-emerald-700 border border-emerald-200'
                      : item.severity === 'P0'
                      ? 'bg-rose-50 text-rose-700 border border-rose-200'
                      : 'bg-amber-50 text-amber-800 border border-amber-200'
                  }`}>
                    {adopted ? `已采用 v${item.manifest.version}` : item.severity === 'P0' ? 'P0 缺图' : '标黄核查'}
                  </span>
                  <span className="font-mono text-[10px] uppercase text-slate-400">{item.category} · EP{(item.eps || [1]).join('/')}</span>
                </div>
                <div className="mt-1.5 text-sm font-semibold text-slate-900">{item.name}</div>
                <div className="mt-1 flex items-center gap-1 text-xs text-slate-500">
                  <AlertTriangle className="h-3 w-3 shrink-0 text-amber-500" />
                  <span className="truncate">{item.flag}</span>
                </div>
              </button>
            )
          })}
          {flagged.length === 0 && (
            <div className="studio-card rounded-xl p-6 text-center text-xs text-emerald-700">
              当前未检出缺图或标黄风险项，可直接放行闸门 1。
            </div>
          )}
        </div>

        <div className="space-y-4 lg:col-span-7">
          {selected ? (
            <div className="studio-panel rounded-2xl p-5 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h3 className="text-base font-semibold text-slate-900">{selected.name}</h3>
                  <p className="text-xs text-slate-500">05-图像资产提示词自动生成 · 支持小冰回抓、Gemini 3 直出与本地上传候选图</p>
                </div>
                <div className="flex rounded-xl border border-slate-200 bg-slate-100/80 p-0.5 text-xs">
                  <button
                    type="button"
                    onClick={() => setChannel('xiaoice')}
                    className={`rounded-lg px-3 py-1 font-medium ${channel === 'xiaoice' ? 'bg-white text-blue-700 shadow-sm' : 'text-slate-600'}`}
                  >
                    小冰文生图 + 回抓
                  </button>
                  <button
                    type="button"
                    onClick={() => setChannel('gemini3')}
                    className={`rounded-lg px-3 py-1 font-medium ${channel === 'gemini3' ? 'bg-white text-blue-700 shadow-sm' : 'text-slate-600'}`}
                  >
                    Gemini 3 直出 {geminiKeyReady ? '' : '(需配Key)'}
                  </button>
                </div>
              </div>

              <div className="grid grid-cols-1 gap-2.5 md:grid-cols-3">
                <input
                  placeholder="可选：原底图本地路径（点击上方画廊图片自动填入）"
                  value={baseImagePath}
                  onChange={(e) => setBaseImagePath(e.target.value)}
                  className="input-ceramic rounded-lg px-3 py-1.5 font-mono text-xs md:col-span-2"
                />
                <select
                  value={aspectRatio}
                  onChange={(e) => setAspectRatio(e.target.value)}
                  className="input-ceramic rounded-lg px-3 py-1.5 text-xs"
                >
                  <option value="9:16">9:16 竖屏</option>
                  <option value="1:1">1:1 孤立道具</option>
                  <option value="16:9">16:9 横屏空景</option>
                  <option value="3:4">3:4 定妆</option>
                </select>
              </div>

              <textarea
                rows={5}
                value={prompt05}
                onChange={(e) => setPrompt05(e.target.value)}
                className="input-ceramic w-full rounded-xl p-3 font-mono text-xs leading-relaxed text-slate-800"
              />

              {channel === 'xiaoice' ? (
                <div className="surface-recessed rounded-xl p-3.5 text-xs space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-semibold text-slate-800">小冰文生图双步闭环（① 填入草稿 → ② 一键回抓结果图到本页）</span>
                    <select
                      value={xiaoiceModel}
                      onChange={(e) => setXiaoiceModel(e.target.value)}
                      className="input-ceramic rounded-lg px-2 py-1 font-mono text-[11px]"
                    >
                      <option value="gemini-3-pro-image-preview">gemini-3-pro-image-preview</option>
                      <option value="gpt-image-2.6-sunburst">gpt-image-2.6-sunburst</option>
                    </select>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      disabled={busy}
                      onClick={runXiaoiceT2I}
                      className="btn-sapphire flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-medium"
                    >
                      {busyLabel === 'xiaoice_t2i' ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Send className="h-3.5 w-3.5" />}
                      1. 填入小冰文生图草稿
                    </button>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => captureFromXiaoice('')}
                      className="btn-ceramic flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-medium text-blue-700"
                    >
                      {busyLabel === 'xiaoice_capture' ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Camera className="h-3.5 w-3.5 text-blue-600" />}
                      2. 回抓小冰结果图到本页
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        navigator.clipboard?.writeText(prompt05)
                        setMsg('已复制 05 图词到剪贴板')
                      }}
                      className="btn-ceramic flex items-center gap-1 rounded-xl px-3 py-2 text-xs"
                    >
                      <Copy className="h-3 w-3" /> 复制图词
                    </button>
                  </div>

                  {xiaoicePageImages.length > 1 && (
                    <div className="space-y-1.5 pt-1">
                      <div className="text-[11px] text-slate-500">小冰页面检测到的其他图片（点击任意缩略图切换回抓）：</div>
                      <div className="flex gap-2 overflow-x-auto pb-1">
                        {xiaoicePageImages.map((im, idx) => (
                          <button
                            key={idx}
                            type="button"
                            onClick={() => captureFromXiaoice(im.url)}
                            className="h-14 w-14 shrink-0 overflow-hidden rounded-lg border border-slate-200 bg-white hover:border-blue-500"
                          >
                            <img src={im.url} alt="" className="h-full w-full object-cover" />
                          </button>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              ) : (
                <div className="surface-recessed rounded-xl p-3.5 text-xs space-y-2.5">
                  {!geminiKeyReady && (
                    <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-amber-900">
                      <span>当前尚未配置独立的 Gemini 图像 API Key（Antigravity 订阅额度仅支持文本，生图需填 Gemini Key 或改用上方「小冰文生图 + 回抓」）。</span>
                      <button type="button" onClick={onOpenSettings} className="font-semibold text-blue-700 underline">
                        去设置填入 Key →
                      </button>
                    </div>
                  )}
                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      disabled={busy || !geminiKeyReady}
                      onClick={runGemini3}
                      className="btn-sapphire flex items-center gap-1.5 rounded-xl px-4 py-2 text-xs font-medium disabled:opacity-45"
                    >
                      {busyLabel === 'gemini3' ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Wand2 className="h-3.5 w-3.5" />}
                      {busyLabel === 'gemini3' ? 'Gemini 3 出图中...' : 'Gemini 3 本地直出'}
                    </button>
                  </div>
                </div>
              )}

              {/* Direct Upload Candidate + Adopt Action */}
              <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-3">
                <div>
                  <input
                    ref={candidateUploadRef}
                    type="file"
                    accept="image/png,image/jpeg,image/webp"
                    className="hidden"
                    onChange={(e) => {
                      const f = e.target.files?.[0]
                      if (f) handleUploadImage(f, true)
                      e.target.value = ''
                    }}
                  />
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => candidateUploadRef.current?.click()}
                    className="btn-ceramic flex items-center gap-1.5 rounded-xl px-3 py-1.5 text-xs font-medium"
                  >
                    <Upload className="h-3.5 w-3.5 text-blue-600" /> 从电脑直接上传新候选图
                  </button>
                </div>

                {generatedRecord?.candidate_path && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={handleAdopt}
                    className="flex items-center gap-1.5 rounded-xl bg-emerald-600 px-4 py-2 text-xs font-semibold text-white shadow-sm hover:bg-emerald-500"
                  >
                    <CheckCircle2 className="h-3.5 w-3.5" /> 采用此候选图并归档至项目文件夹
                  </button>
                )}
              </div>

              <div className="pt-1">
                <div className="mb-2 flex items-center gap-1.5 text-xs font-medium text-slate-600">
                  <ImageIcon className="h-3.5 w-3.5 text-blue-600" /> 图像验收对比台（原底图 vs 新候选图）
                </div>
                <CompareSlider
                  beforeSrc={baseImagePath ? imageUrl(baseImagePath) : ''}
                  afterSrc={generatedRecord?.candidate_path ? imageUrl(generatedRecord.candidate_path) : ''}
                />
              </div>
            </div>
          ) : (
            <div className="studio-panel rounded-2xl p-8 text-center text-xs text-slate-500">
              请在左侧选择待核查资产，或直接将参考图片拖入上方本地资产画廊。
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
