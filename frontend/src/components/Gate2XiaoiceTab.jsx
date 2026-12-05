import React, { useEffect, useRef, useState } from 'react'
import {
  Cpu,
  Send,
  ShieldCheck,
  RefreshCw,
  Radio,
  Bell,
  CheckCircle2,
  AlertTriangle,
  Copy,
  ExternalLink,
  Chrome,
  Loader2,
} from 'lucide-react'
import { api } from '../api'

const XIAOICE_TARGET_URL = 'https://aigc-api-tool.xiaoice.com/model-call/call'

export default function Gate2XiaoiceTab({ projectId, project, segments, onRefresh }) {
  const [selectedSeg, setSelectedSeg] = useState(segments?.[0]?.segment_id || '')
  const [compiled, setCompiled] = useState(null)
  const [ledgerEvents, setLedgerEvents] = useState([])
  const [ledgerCheck, setLedgerCheck] = useState(null)
  const [xiaoiceInfo, setXiaoiceInfo] = useState(null)
  const [poller, setPoller] = useState(null)
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState('')
  const [errMsg, setErrMsg] = useState('')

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
    const [led, pol] = await Promise.all([
      api(`/api/ledger/events${project?.novel_id ? `?ip=${encodeURIComponent(project.novel_id)}` : ''}`).catch(() => ({ events: [] })),
      api('/api/poller/status').catch(() => null),
    ])
    if (!mountedRef.current) return
    setLedgerEvents(led.events || [])
    setPoller(pol)
  }

  async function checkAuthStatus({ silent = false } = {}) {
    if (!silent) setAuthChecking(true)
    try {
      const res = await api('/api/cdp/xiaoice/auth-status')
      if (!mountedRef.current) return null
      setAuthState(res)
      if (!silent) {
        if (res.status === 'ready') setMsg('小冰视频表单页已就绪（9222 专属浏览器登录态在线）')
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
    api(`/api/ledger/check?ip=${encodeURIComponent(project.novel_id)}&episode=${Number(m[1])}&segment=${Number(m[2])}&kind=video`)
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
          ? `V4.6 原生编译成功 (${res.compiled.source})：已生成小冰官方单任务 JSON`
          : `编译检出 ${issues.length} 项槽位提示，请核查`
      )
    } catch (err) {
      setErrMsg(`编译失败：${err.message}`)
    } finally {
      setBusy(false)
    }
  }

  async function fillDraftOnly() {
    const payload = compiled?.jobs?.[0]?.payload
    if (!payload) {
      setErrMsg('请先点击「V4.6 编译 JSON」生成单任务载荷')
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
        setMsg(`已填入小冰草稿（0 费用，未自动点击提交）：共 ${res.filled_chars} 字符`)
      } else {
        setErrMsg(res.reason || '填稿未完成，请确认该段已通过 A05 审查且专属 9222 浏览器已登录小冰')
      }
    } catch (err) {
      setErrMsg(`填草稿失败：${err.message}`)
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
      {/* Dedicated 9222 Chrome & WeCom Auth Card */}
      <div className="studio-panel rounded-2xl p-5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="space-y-1">
            <div className="flex items-center gap-2">
              <span className={`h-2.5 w-2.5 rounded-full ${
                authStatus === 'ready' ? 'bg-emerald-500' : authStatus === 'auth_required' ? 'bg-amber-500' : 'bg-rose-500'
              }`} />
              <h2 className="text-sm font-semibold text-slate-900">
                小冰企业微信专属通道状态：
                {authStatus === 'ready' && <span className="text-emerald-700"> 已就绪（复用 9222 专属 Chrome 登录态）</span>}
                {authStatus === 'auth_required' && <span className="text-amber-700"> 待企业微信扫码确认</span>}
                {authStatus === 'chrome_unavailable' && <span className="text-rose-700"> 专属 9222 浏览器尚未启动</span>}
                {authStatus === 'loading' && <span className="text-slate-500"> 正在检测...</span>}
              </h2>
            </div>
            <p className="text-xs text-slate-500">
              点击右侧按钮启动固定 9222 端口专属 Chrome，扫码登录一次企业微信即可永久保存会话，彻底绕开 Chrome 原生远程调试弹窗。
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
              {authStatus === 'ready' ? '聚焦小冰专属 Chrome' : '一键启动专属 Chrome (9222) 并打开小冰'}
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
              <Radio className={`h-3.5 w-3.5 ${poller?.running ? 'animate-pulse text-emerald-600' : 'text-slate-500'}`} />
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

      {/* V4.6 Compiler & Safe Draft Fill */}
      <div className="studio-panel rounded-2xl p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2">
            <select
              value={selectedSeg}
              onChange={(e) => setSelectedSeg(e.target.value)}
              className="input-ceramic rounded-lg px-3 py-1.5 font-mono text-xs font-semibold"
            >
              {(segments || []).map((s) => (
                <option key={s.segment_id} value={s.segment_id}>{s.segment_id} ({s.filename})</option>
              ))}
            </select>
            {ledgerCheck && (
              <span className={`rounded-md px-2.5 py-1 font-mono text-[11px] font-semibold ${
                ledgerCheck.status === 'new'
                  ? 'bg-emerald-50 text-emerald-700 border border-emerald-200'
                  : 'bg-blue-50 text-blue-700 border border-blue-200'
              }`}>
                防重台账：{ledgerCheck.status}
              </span>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={busy || !selectedSeg}
              onClick={() => runCompile(selectedSeg)}
              className="btn-ceramic flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-medium"
            >
              <Cpu className="h-3.5 w-3.5 text-blue-600" /> 1. V4.6 编译官方 JSON
            </button>
            {job?.payload && (
              <button
                type="button"
                onClick={() => {
                  navigator.clipboard?.writeText(JSON.stringify(job.payload, null, 2))
                  setMsg('已复制完整小冰单任务 JSON 到剪贴板（可在小冰页面点「从剪贴板填入」）')
                }}
                className="btn-ceramic flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-medium"
              >
                <Copy className="h-3.5 w-3.5 text-slate-600" /> 复制单任务 JSON
              </button>
            )}
            <button
              type="button"
              disabled={busy || !job}
              onClick={fillDraftOnly}
              className="btn-sapphire flex items-center gap-1.5 rounded-xl px-4 py-2 text-xs font-medium disabled:opacity-45"
            >
              <Send className="h-3.5 w-3.5" /> 2. 自动填入小冰草稿
            </button>
          </div>
        </div>

        {compiled && (
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <div className="surface-recessed rounded-xl p-3.5 space-y-2">
              <div className="text-xs font-semibold text-slate-800">编译后带【图N】/【IPN】槽位正文预览</div>
              <pre className="max-h-72 overflow-auto whitespace-pre-wrap font-mono text-[11px] leading-relaxed text-slate-700">
                {compiledPrompt || '（无正文）'}
              </pre>
            </div>
            <div className="surface-recessed rounded-xl p-3.5 space-y-2">
              <div className="text-xs font-semibold text-slate-800">官方单任务载荷 JSON（Seedance 2.5 · 30s · 9:16）</div>
              <pre className="max-h-72 overflow-auto whitespace-pre-wrap font-mono text-[11px] leading-relaxed text-slate-700">
                {JSON.stringify(job?.payload || compiled, null, 2)}
              </pre>
            </div>
          </div>
        )}
      </div>

      {/* Shared SQLite Deduplication Ledger */}
      <div className="studio-panel rounded-2xl p-5 space-y-3">
        <div className="flex items-center justify-between">
          <h3 className="text-xs font-semibold text-slate-800">共享 SQLite 提交台账记录（防重复扣费）</h3>
          <button type="button" onClick={refreshMeta} className="btn-ceramic rounded-lg px-2.5 py-1 text-[11px]">刷新台账</button>
        </div>
        {ledgerEvents.length > 0 ? (
          <div className="max-h-56 overflow-auto rounded-xl border border-slate-200">
            <table className="w-full text-left font-mono text-[11px]">
              <thead className="bg-slate-50 text-slate-500">
                <tr>
                  <th className="px-3 py-2">集段</th>
                  <th className="px-3 py-2">状态</th>
                  <th className="px-3 py-2">任务号</th>
                  <th className="px-3 py-2">更新时间</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 bg-white text-slate-700">
                {ledgerEvents.map((ev, i) => (
                  <tr key={i}>
                    <td className="px-3 py-2 font-semibold">EP{String(ev.episode || 0).padStart(2, '0')}-S{String(ev.segment || 0).padStart(2, '0')}</td>
                    <td className="px-3 py-2">{ev.status}</td>
                    <td className="px-3 py-2 text-blue-700">{ev.task_id || '—'}</td>
                    <td className="px-3 py-2 text-slate-400">{ev.updated_at}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="surface-recessed rounded-xl py-6 text-center text-xs text-slate-500">
            当前剧目暂无已登记的小冰付费提交记录
          </div>
        )}
      </div>
    </div>
  )
}
