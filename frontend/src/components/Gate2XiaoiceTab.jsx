import React, { useEffect, useRef, useState } from 'react'
import {
  Cpu,
  Send,
  RefreshCw,
  Radio,
  CheckCircle2,
  AlertTriangle,
  Copy,
  Chrome,
  Loader2,
  Layers,
  FileCheck2,
  ShieldCheck,
} from 'lucide-react'
import {
  api,
  compileXiaoiceBatch,
  executeXiaoiceBatch,
  fetchXiaoiceWorkflowOverview,
  reconcileXiaoiceLedger,
} from '../api'

export default function Gate2XiaoiceTab({ projectId, project, segments, onRefresh }) {
  const [selectedSeg, setSelectedSeg] = useState(segments?.[0]?.segment_id || '')
  const [compiled, setCompiled] = useState(null)
  const [batchCompiled, setBatchCompiled] = useState(null)
  const [workflowOverview, setWorkflowOverview] = useState(null)
  const [ledgerEvents, setLedgerEvents] = useState([])
  const [ledgerCheck, setLedgerCheck] = useState(null)
  const [poller, setPoller] = useState(null)
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState('')
  const [errMsg, setErrMsg] = useState('')

  // Batch & WFId Reconcile controls
  const [confirmSubmit, setConfirmSubmit] = useState(false)
  const [wfidInput, setWfidInput] = useState('')
  const [reconcileResult, setReconcileResult] = useState(null)

  const [authState, setAuthState] = useState(null)
  const [authChecking, setAuthChecking] = useState(false)
  const [authOpening, setAuthOpening] = useState(false)

  const mountedRef = useRef(true)

  useEffect(() => {
    mountedRef.current = true
    return () => {
      mountedRef.current = false
    }
  }, [])

  async function refreshMeta() {
    const [led, pol, ov] = await Promise.all([
      api(`/api/ledger/events${project?.novel_id ? `?ip=${encodeURIComponent(project.novel_id)}` : ''}`).catch(() => ({
        events: [],
      })),
      api('/api/poller/status').catch(() => null),
      fetchXiaoiceWorkflowOverview(projectId).catch(() => null),
    ])
    if (!mountedRef.current) return
    setLedgerEvents(led.events || [])
    setPoller(pol)
    if (ov) setWorkflowOverview(ov)
  }

  async function checkAuthStatus({ silent = false } = {}) {
    if (!silent) setAuthChecking(true)
    try {
      const res = await api('/api/cdp/xiaoice/auth-status')
      if (!mountedRef.current) return null
      setAuthState(res)
      if (!silent) {
        if (res.status === 'ready') setMsg('小冰视频表单页已就绪（复用同剧标签页与登录态，0 重搜弹窗）')
        else setMsg(res.message || '')
      }
      return res
    } catch (err) {
      if (!silent && mountedRef.current) setErrMsg(err.message)
      return null
    } finally {
      if (!silent && mountedRef.current) setAuthChecking(false)
    }
  }

  async function launchDedicatedChrome() {
    setAuthOpening(true)
    setErrMsg('')
    setMsg('')
    try {
      const res = await api('/api/cdp/launch-studio-chrome', {
        method: 'POST',
        body: JSON.stringify({ project_id: projectId, port: 9222 }),
      })
      setMsg(res.message)
      setTimeout(() => checkAuthStatus({ silent: true }), 1200)
      onRefresh?.()
    } catch (err) {
      setErrMsg(`启动专属 Chrome 失败：${err.message}`)
    } finally {
      setAuthOpening(false)
    }
  }

  useEffect(() => {
    refreshMeta()
  }, [projectId, project?.novel_id])

  useEffect(() => {
    checkAuthStatus({ silent: true })
  }, [])

  useEffect(() => {
    if (segments?.length && !selectedSeg) {
      setSelectedSeg(segments[0].segment_id)
    }
  }, [segments])

  useEffect(() => {
    if (!project?.novel_id || !selectedSeg) {
      setLedgerCheck(null)
      return
    }
    const m = /^EP(\d+)-S(\d+)$/i.exec(selectedSeg)
    if (!m) return
    api(
      `/api/ledger/check?ip=${encodeURIComponent(project.novel_id)}&episode=${Number(m[1])}&segment=${Number(
        m[2]
      )}&kind=video`
    )
      .then(setLedgerCheck)
      .catch(() => setLedgerCheck(null))
  }, [project?.novel_id, selectedSeg])

  async function runCompile(segId = selectedSeg) {
    if (!projectId || !segId) return
    setBusy(true)
    setErrMsg('')
    setMsg('')
    try {
      const res = await api(`/api/projects/${projectId}/compile/${segId}`, { method: 'POST' })
      setCompiled(res.compiled)
      const issues = res.compiled?.issues || []
      setMsg(
        issues.length === 0
          ? `V4.6 官方 JSON 编译完成：已完成英文人设【IPN】与场景/道具【图N】精准绑定`
          : `编译检出 ${issues.length} 项槽位提示，请核查`
      )
    } catch (err) {
      setErrMsg(`编译失败：${err.message}`)
    } finally {
      setBusy(false)
    }
  }

  async function runBatchWorkflowCompile() {
    if (!projectId) return
    setBusy(true)
    setErrMsg('')
    setMsg('')
    try {
      const segIds = (segments || []).map((s) => s.segment_id)
      const res = await compileXiaoiceBatch({
        project_id: projectId,
        segment_ids: segIds,
        novel_id: project?.novel_id || '',
      })
      setBatchCompiled(res)
      setMsg(
        `批量官方 JSON 编译完成（适配 10/11/12 小冰技能规范）：共就绪 ${
          res.jobs?.length ?? res.compiled_count ?? segIds.length
        } 段任务`
      )
    } catch (err) {
      setErrMsg(`整批 JSON 编译失败：${err.message}`)
    } finally {
      setBusy(false)
    }
  }

  async function runBatchClaimAndFill() {
    setBusy(true)
    setErrMsg('')
    setMsg('')
    try {
      const segIds = selectedSeg ? [selectedSeg] : (segments || []).map((s) => s.segment_id)
      const res = await executeXiaoiceBatch({
        project_id: projectId,
        segment_ids: segIds,
        novel_id: project?.novel_id || '',
        reuse_same_tab: true,
        confirm_submit: confirmSubmit,
        dry_run: false,
      })
      setMsg(
        res.message ||
          `已完成逐项认领防重与同剧页面${confirmSubmit ? '提交登记 WFId' : '安全只填稿（未点击提交扣费）'}！`
      )
      await refreshMeta()
    } catch (err) {
      setErrMsg(`批量认领填稿失败：${err.message}`)
    } finally {
      setBusy(false)
    }
  }

  async function fillDraftOnly() {
    const payload = compiled?.jobs?.[0]?.payload
    if (!payload) {
      await runBatchClaimAndFill()
      return
    }
    setBusy(true)
    setErrMsg('')
    try {
      const res = await api('/api/xiaoice/fill-draft', {
        method: 'POST',
        body: JSON.stringify({
          payload,
          project_id: projectId || null,
          segment_id: selectedSeg || null,
        }),
      })
      if (res.ok) {
        setMsg(`已复用同剧页面填入小冰草稿（0 费用，默认只填稿不提交）：共 ${res.filled_chars} 字符`)
      } else {
        setErrMsg(res.reason || '填稿拦截：请确认该段已通过审查且 9222 浏览器已登录小冰')
      }
    } catch (err) {
      setErrMsg(`填草稿失败：${err.message}`)
    } finally {
      setBusy(false)
    }
  }

  async function runWfidReconcile(e) {
    e?.preventDefault()
    setBusy(true)
    setErrMsg('')
    try {
      const res = await reconcileXiaoiceLedger({
        project_id: projectId,
        ip: project?.novel_id || projectId || 'default_ip',
        segment_id: selectedSeg,
        wfid: wfidInput.trim(),
      })
      setReconcileResult(res)
      setWfidInput('')
      setMsg(res.message || '已完成 WFId 回执与防重台账断点对账')
      await refreshMeta()
    } catch (err) {
      setErrMsg(`台账回执对账失败：${err.message}`)
    } finally {
      setBusy(false)
    }
  }

  async function togglePoller() {
    setBusy(true)
    try {
      const next = poller?.running
        ? await api('/api/poller/stop', { method: 'POST' })
        : await api('/api/poller/start?interval_seconds=60', { method: 'POST' })
      setPoller(next)
    } finally {
      setBusy(false)
    }
  }

  const job = compiled?.jobs?.[0]
  const compiledPrompt = job?.payload?.Input?.wf?.prompt || ''
  const authStatus = authState?.status || 'loading'

  return (
    <div className="space-y-4">
      {/* 01 / 10 / 11 / 12 Xiaoice Pipeline Standard Banner */}
      <div className="zx-gradient-hero rounded-2xl p-4 space-y-2.5 text-xs">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 font-bold text-slate-900">
            <ShieldCheck className="h-4 w-4 text-blue-600" />
            <span>小冰标准自动化总控流（100% 对齐 01 / 10 / 11 / 12 技能铁律）</span>
          </div>
          <span className="rounded-full bg-white/90 px-2.5 py-0.5 font-mono text-[10px] font-bold text-blue-700">
            默认只填稿不提交 · 有人脸走【IPN】· 0重搜弹窗
          </span>
        </div>
        <div className="flex flex-wrap gap-1.5 text-[11px]">
          {[
            '① 七栏定稿完整保留（严禁 2500 字截断）',
            '② 官方 JSON 批量编译（英文人设/场景/道具精准槽位）',
            '③ 复用同剧标签页（全剧只查一次库）',
            '④ SHA-256 逐项认领防重',
            '⑤ 默认只填稿 · 确认后捕获 WFId 对账',
          ].map((rule) => (
            <span
              key={rule}
              className="rounded-lg border border-blue-200/70 bg-white/85 px-2.5 py-1 font-medium text-slate-700"
            >
              {rule}
            </span>
          ))}
        </div>
      </div>

      {/* Dedicated 9222 Chrome & WeCom Auth Card */}
      <div className="studio-panel rounded-2xl p-5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="space-y-1">
            <div className="flex items-center gap-2">
              <span
                className={`h-2.5 w-2.5 rounded-full ${
                  authStatus === 'ready'
                    ? 'bg-emerald-500'
                    : authStatus === 'auth_required'
                    ? 'bg-amber-500'
                    : 'bg-rose-500'
                }`}
              />
              <h2 className="text-sm font-semibold text-slate-900">
                小冰企业微信托管会话状态：
                {authStatus === 'ready' && (
                  <span className="text-emerald-700"> 已就绪（复用同剧专属 Chrome 标签页）</span>
                )}
                {authStatus === 'auth_required' && <span className="text-amber-700"> 待企业微信扫码确认</span>}
                {authStatus === 'chrome_unavailable' && (
                  <span className="text-rose-700"> 专属 9222 浏览器尚未启动</span>
                )}
                {authStatus === 'loading' && <span className="text-slate-500"> 正在检测...</span>}
              </h2>
            </div>
            <p className="text-xs text-slate-500">
              复用同一浏览器标签页连续导入官方 JSON，不反复打开搜索弹窗或点击重置。
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={authOpening}
              onClick={launchDedicatedChrome}
              className="btn-sapphire flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-medium"
            >
              {authOpening ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Chrome className="h-3.5 w-3.5" />}
              {authStatus === 'ready' ? '聚焦小冰专属 Chrome' : '启动 9222 托管浏览器并打开小冰'}
            </button>
            <button
              type="button"
              disabled={authChecking}
              onClick={() => checkAuthStatus({ silent: false })}
              className="btn-ceramic flex items-center gap-1 rounded-xl px-3 py-2 text-xs font-medium"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${authChecking ? 'animate-spin' : ''}`} /> 重新检测
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={togglePoller}
              className={`flex items-center gap-1.5 rounded-xl border px-3 py-2 text-xs font-medium ${
                poller?.running ? 'border-emerald-300 bg-emerald-50 text-emerald-800' : 'btn-ceramic'
              }`}
            >
              <Radio
                className={`h-3.5 w-3.5 ${poller?.running ? 'animate-pulse text-emerald-600' : 'text-slate-500'}`}
              />
              {poller?.running ? '60s 盯出片运行中' : '开启 60s 盯出片'}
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

      {/* Official JSON Batch Compiler + Claim-and-Fill */}
      <div className="studio-panel rounded-2xl p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2">
            <select
              value={selectedSeg}
              onChange={(e) => setSelectedSeg(e.target.value)}
              className="input-ceramic rounded-lg px-3 py-1.5 font-mono text-xs font-semibold"
            >
              {(segments || []).map((s) => (
                <option key={s.segment_id} value={s.segment_id}>
                  {s.segment_id} ({s.filename})
                </option>
              ))}
            </select>
            {ledgerCheck && (
              <span
                className={`rounded-md px-2.5 py-1 font-mono text-[11px] font-semibold ${
                  ledgerCheck.status === 'new'
                    ? 'border border-emerald-200 bg-emerald-50 text-emerald-700'
                    : 'border border-blue-200 bg-blue-50 text-blue-700'
                }`}
              >
                防重认领状态：{ledgerCheck.status}
              </span>
            )}
            <label className="flex items-center gap-1.5 text-[11px] font-medium text-slate-600">
              <input
                type="checkbox"
                checked={confirmSubmit}
                onChange={(e) => setConfirmSubmit(e.target.checked)}
              />
              获准点击「提交」（默认不勾选，严格只填草稿）
            </label>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={busy || !selectedSeg}
              onClick={() => runCompile(selectedSeg)}
              className="btn-ceramic flex items-center gap-1.5 rounded-xl px-3 py-2 text-xs font-semibold"
            >
              <Cpu className="h-3.5 w-3.5 text-blue-600" /> 单段编译官方 JSON
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={runBatchWorkflowCompile}
              className="btn-ceramic flex items-center gap-1.5 rounded-xl px-3 py-2 text-xs font-semibold text-blue-700"
            >
              <Layers className="h-3.5 w-3.5" /> 整批 JSON 预审编译
            </button>
            {job?.payload && (
              <button
                type="button"
                onClick={() => {
                  navigator.clipboard?.writeText(JSON.stringify(job.payload, null, 2))
                  setMsg('已复制小冰官方 JSON 到剪贴板（可在小冰页面点「从剪贴板填入」）')
                }}
                className="btn-ceramic flex items-center gap-1.5 rounded-xl px-3 py-2 text-xs font-medium"
              >
                <Copy className="h-3.5 w-3.5 text-slate-600" /> 复制 JSON
              </button>
            )}
            <button
              type="button"
              disabled={busy}
              onClick={fillDraftOnly}
              className="btn-sapphire flex items-center gap-1.5 rounded-xl px-4 py-2 text-xs font-semibold"
            >
              <Send className="h-3.5 w-3.5" /> 认领防重 &amp; {confirmSubmit ? '提交记 WFId' : '只填草稿'}
            </button>
          </div>
        </div>

        {batchCompiled && (
          <div className="surface-recessed rounded-xl p-3 text-xs">
            <div className="font-bold text-blue-900">
              整批预检与 JSON 编译摘要（P0/P1 极速审查）：
            </div>
            <pre className="mt-1.5 max-h-40 overflow-auto font-mono text-[11px] text-slate-700">
              {JSON.stringify(batchCompiled, null, 2)}
            </pre>
          </div>
        )}

        {compiled && (
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <div className="surface-recessed rounded-xl p-3.5 space-y-2">
              <div className="text-xs font-semibold text-slate-800">编译后带【IPN】/【图N】绑定槽位全文</div>
              <pre className="max-h-72 overflow-auto whitespace-pre-wrap font-mono text-[11px] leading-relaxed text-slate-700">
                {compiledPrompt || '（无正文）'}
              </pre>
            </div>
            <div className="surface-recessed rounded-xl p-3.5 space-y-2">
              <div className="text-xs font-semibold text-slate-800">小冰官方单任务 JSON（Seedance 2.5 · 30s · 9:16）</div>
              <pre className="max-h-72 overflow-auto whitespace-pre-wrap font-mono text-[11px] leading-relaxed text-slate-700">
                {JSON.stringify(job?.payload || compiled, null, 2)}
              </pre>
            </div>
          </div>
        )}
      </div>

      {/* WFId Receipt Reconciliation & Deduplication Ledger */}
      <div className="studio-panel rounded-2xl p-5 space-y-3 text-xs">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="flex items-center gap-1.5 text-xs font-bold text-slate-900">
              <FileCheck2 className="h-4 w-4 text-blue-600" /> WFId 回执登记与共享防重台账对账
            </h3>
            <p className="text-[11px] text-slate-500">
              支持登记或核对小冰 `POST /api/Workflow/Create` 返回的 `WFId`，处理 `pending_reconcile` 断点续接，杜绝重复扣费。
            </p>
          </div>
          <button type="button" onClick={refreshMeta} className="btn-ceramic rounded-lg px-2.5 py-1 text-[11px]">
            刷新台账
          </button>
        </div>

        <form onSubmit={runWfidReconcile} className="flex flex-wrap items-center gap-2">
          <input
            value={wfidInput}
            onChange={(e) => setWfidInput(e.target.value)}
            placeholder="可选：输入小冰回执 WFId（留空则扫描并自动对账当前批次状态）"
            className="input-ceramic flex-1 rounded-lg px-3 py-1.5 font-mono text-xs"
          />
          <button type="submit" disabled={busy} className="btn-ceramic rounded-lg px-3.5 py-1.5 font-semibold text-blue-700">
            执行 WFId 台账对账
          </button>
        </form>

        {reconcileResult && (
          <pre className="surface-recessed max-h-32 overflow-auto rounded-xl p-2.5 font-mono text-[11px] text-slate-700">
            {JSON.stringify(reconcileResult, null, 2)}
          </pre>
        )}

        {workflowOverview?.summary && (
          <div className="rounded-xl bg-blue-50/70 px-3 py-2 text-[11px] text-blue-900">
            {workflowOverview.summary}
          </div>
        )}

        {ledgerEvents.length > 0 ? (
          <div className="max-h-56 overflow-auto rounded-xl border border-slate-200">
            <table className="w-full text-left font-mono text-[11px]">
              <thead className="bg-slate-50 text-slate-500">
                <tr>
                  <th className="px-3 py-2">集段</th>
                  <th className="px-3 py-2">状态</th>
                  <th className="px-3 py-2">WFId / 任务号</th>
                  <th className="px-3 py-2">更新时间</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 bg-white text-slate-700">
                {ledgerEvents.map((ev, i) => (
                  <tr key={i}>
                    <td className="px-3 py-2 font-semibold">
                      EP{String(ev.episode || 0).padStart(2, '0')}-S{String(ev.segment || 0).padStart(2, '0')}
                    </td>
                    <td className="px-3 py-2">{ev.status}</td>
                    <td className="px-3 py-2 text-blue-700">{ev.task_id || ev.wfid || '—'}</td>
                    <td className="px-3 py-2 text-slate-400">{ev.updated_at}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="surface-recessed rounded-xl py-5 text-center text-xs text-slate-500">
            当前剧目暂无已扣费提交记录（所有演练与草稿填入均 0 扣费）
          </div>
        )}
      </div>
    </div>
  )
}
