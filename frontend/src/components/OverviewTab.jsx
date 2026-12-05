import React, { useState } from 'react'
import { CheckCircle2, AlertTriangle, Cpu, Sparkles, Database, ExternalLink, Plus, Save } from 'lucide-react'
import { api } from '../api'

export default function OverviewTab({ projectDetail, health, onRefresh, onOpenTab }) {
  const [showCreate, setShowCreate] = useState(false)
  const [form, setForm] = useState({
    name: '',
    script_path: '',
    novel_id: '',
    scene_table_url: '',
    cast_table_url: '',
    prop_table_url: '',
    ep_start: 1,
    ep_end: 9,
  })
  const [saving, setSaving] = useState(false)
  const [msg, setMsg] = useState('')

  const project = projectDetail?.project
  const segments = projectDetail?.segments || []
  const assetsSummary = projectDetail?.assets_summary || { flagged_count: 0, p0_count: 0, warn_count: 0 }
  const tokenLedger = projectDetail?.token_ledger || { zero_token_runs: {}, estimated_saved_tokens: 0, estimated_ai_tokens: 0 }

  async function handleCreate(e) {
    e.preventDefault()
    setSaving(true)
    setMsg('')
    try {
      await api('/api/projects', {
        method: 'POST',
        body: JSON.stringify({
          name: form.name,
          script_path: form.script_path,
          novel_id: form.novel_id,
          scene_table_url: form.scene_table_url,
          cast_table_url: form.cast_table_url,
          prop_table_url: form.prop_table_url,
          episode_range: [Number(form.ep_start), Number(form.ep_end)],
        }),
      })
      setShowCreate(false)
      setMsg('新剧目已建档')
      onRefresh()
    } catch (err) {
      setMsg(`建档失败: ${err.message}`)
    } finally {
      setSaving(false)
    }
  }

  async function toggleGate1() {
    if (!project) return
    await api(`/api/projects/${project.id}/state`, {
      method: 'PATCH',
      body: JSON.stringify({ gate1_approved: !project.gate1_approved }),
    })
    onRefresh()
  }

  return (
    <div className="space-y-6">
      {/* Top KPI Cards */}
      <div className="grid grid-cols-1 gap-4 md:grid-cols-4">
        <div className="rounded-2xl border border-zinc-800 bg-zinc-900/70 p-5">
          <div className="flex items-center justify-between text-xs text-zinc-400">
            <span>已发现七栏定稿</span>
            <Sparkles className="h-4 w-4 text-amber-400" />
          </div>
          <div className="mt-2 text-3xl font-bold text-zinc-100">{segments.length} <span className="text-sm font-normal text-zinc-500">段</span></div>
          <button onClick={() => onOpenTab('prompts')} className="mt-3 text-xs text-amber-400 hover:underline">
            前往七栏工作台 →
          </button>
        </div>

        <div className="rounded-2xl border border-zinc-800 bg-zinc-900/70 p-5">
          <div className="flex items-center justify-between text-xs text-zinc-400">
            <span>闸门 1 · 待处理资产</span>
            <AlertTriangle className="h-4 w-4 text-rose-400" />
          </div>
          <div className="mt-2 text-3xl font-bold text-zinc-100">
            {assetsSummary.flagged_count}
            <span className="ml-2 text-xs font-medium text-rose-400">P0:{assetsSummary.p0_count}</span>
            <span className="ml-1.5 text-xs font-medium text-amber-400">标黄:{assetsSummary.warn_count}</span>
          </div>
          <button onClick={() => onOpenTab('gate1')} className="mt-3 text-xs text-amber-400 hover:underline">
            进入资产核图与补图台 →
          </button>
        </div>

        <div className="rounded-2xl border border-zinc-800 bg-zinc-900/70 p-5">
          <div className="flex items-center justify-between text-xs text-zinc-400">
            <span>0-Token 引擎已省 Token</span>
            <Cpu className="h-4 w-4 text-emerald-400" />
          </div>
          <div className="mt-2 text-3xl font-bold text-emerald-400">
            {(tokenLedger.estimated_saved_tokens / 10000).toFixed(1)} <span className="text-sm font-normal text-zinc-400">万</span>
          </div>
          <div className="mt-3 text-xs text-zinc-500">
            拆段 {tokenLedger.zero_token_runs?.script_parses || 0} · 提表 {tokenLedger.zero_token_runs?.cdp_extractions || 0} · 硬检 {tokenLedger.zero_token_runs?.hard_validations || 0} · 编译 {tokenLedger.zero_token_runs?.batch_compilations || 0}
          </div>
        </div>

        <div className="rounded-2xl border border-zinc-800 bg-zinc-900/70 p-5">
          <div className="flex items-center justify-between text-xs text-zinc-400">
            <span>本地引擎健康状态</span>
            <Database className="h-4 w-4 text-sky-400" />
          </div>
          <div className="mt-2 space-y-1 text-xs">
            <div className="flex items-center justify-between">
              <span className="text-zinc-400">V4.6 编译器 &amp; 硬检</span>
              <span className={health?.skills_ready?.validate_prompt && health?.skills_ready?.batch_form && health?.skills_ready?.ledger ? 'text-emerald-400' : 'text-rose-400'}>
                {health?.skills_ready?.validate_prompt && health?.skills_ready?.batch_form && health?.skills_ready?.ledger ? '就绪' : '缺少脚本'}
              </span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-zinc-400">Chrome CDP (9222)</span>
              <span className={health?.chrome_cdp?.connected ? 'text-emerald-400' : 'text-amber-400'}>
                {health?.chrome_cdp?.connected ? `已连接 (${health.chrome_cdp.tab_count} 页)` : '未开启调试端口'}
              </span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-zinc-400">Gemini 3 直出密钥</span>
              <span className={health?.gemini?.configured ? 'text-emerald-400' : 'text-amber-400'}>
                {health?.gemini?.configured ? '已配置' : '未设环境变量'}
              </span>
            </div>
          </div>
        </div>
      </div>

      {/* Current Project Config & Two Gates */}
      {project && (
        <div className="rounded-2xl border border-zinc-800 bg-zinc-900/60 p-6">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-lg font-semibold text-zinc-100">{project.name}</h2>
              <p className="mt-0.5 font-mono text-xs text-zinc-400">剧目 IP: {project.novel_id || '未填写'} · 目录: {project.root_dir}</p>
            </div>
            <div className="flex items-center gap-2">
              <button
                onClick={toggleGate1}
                className={`flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                  project.gate1_approved
                    ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/40'
                    : 'bg-zinc-800 text-zinc-300 hover:bg-zinc-700'
                }`}
              >
                <CheckCircle2 className="h-3.5 w-3.5" />
                {project.gate1_approved ? '闸门 1 已放行' : '标记闸门 1 放行'}
              </button>
              <button
                onClick={() => setShowCreate(!showCreate)}
                className="flex items-center gap-1.5 rounded-lg bg-amber-500 px-3 py-1.5 text-xs font-semibold text-zinc-950 hover:bg-amber-400"
              >
                <Plus className="h-3.5 w-3.5" /> 新建剧目
              </button>
            </div>
          </div>

          <div className="mt-4 grid grid-cols-1 gap-3 text-xs md:grid-cols-3">
            <div className="rounded-xl border border-zinc-800 bg-zinc-950/60 p-3">
              <div className="text-zinc-500">原剧本路径</div>
              <div className="mt-1 truncate font-mono text-zinc-200" title={project.script_path}>{project.script_path || '未绑定'}</div>
            </div>
            <div className="rounded-xl border border-zinc-800 bg-zinc-950/60 p-3">
              <div className="text-zinc-500">飞书场景 / 人设表</div>
              <div className="mt-1 flex flex-col gap-1">
                {project.scene_table_url && (
                  <a href={project.scene_table_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-sky-400 hover:underline">
                    场景表 <ExternalLink className="h-3 w-3" />
                  </a>
                )}
                {project.cast_table_url && (
                  <a href={project.cast_table_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-sky-400 hover:underline">
                    人设表 <ExternalLink className="h-3 w-3" />
                  </a>
                )}
              </div>
            </div>
            <div className="rounded-xl border border-zinc-800 bg-zinc-950/60 p-3">
              <div className="text-zinc-500">小冰道具库 &amp; 批次范围</div>
              <div className="mt-1 flex items-center justify-between">
                <span className="text-zinc-200">EP{String(project.episode_range?.[0] || 1).padStart(2, '0')} – EP{String(project.episode_range?.[1] || 9).padStart(2, '0')}</span>
                {project.prop_table_url && (
                  <a href={project.prop_table_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-sky-400 hover:underline">
                    道具库 <ExternalLink className="h-3 w-3" />
                  </a>
                )}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* New Project Form */}
      {showCreate && (
        <form onSubmit={handleCreate} className="rounded-2xl border border-amber-500/40 bg-zinc-900 p-6 space-y-4">
          <h3 className="text-base font-semibold text-amber-400">新建剧目档案（零侵入写入桌面目录）</h3>
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <input required placeholder="剧目名称（如 My_New_Drama）" value={form.name} onChange={e => setForm({ ...form, name: e.target.value })} className="rounded-lg border border-zinc-700 bg-zinc-950 px-3 py-2 text-sm text-zinc-100" />
            <input placeholder="剧目 IP（feishu_xxx）" value={form.novel_id} onChange={e => setForm({ ...form, novel_id: e.target.value })} className="rounded-lg border border-zinc-700 bg-zinc-950 px-3 py-2 text-sm text-zinc-100" />
            <input placeholder="原剧本绝对路径（.md）" value={form.script_path} onChange={e => setForm({ ...form, script_path: e.target.value })} className="rounded-lg border border-zinc-700 bg-zinc-950 px-3 py-2 text-sm text-zinc-100 md:col-span-2" />
            <input placeholder="飞书场景表链接" value={form.scene_table_url} onChange={e => setForm({ ...form, scene_table_url: e.target.value })} className="rounded-lg border border-zinc-700 bg-zinc-950 px-3 py-2 text-sm text-zinc-100" />
            <input placeholder="飞书人设表链接" value={form.cast_table_url} onChange={e => setForm({ ...form, cast_table_url: e.target.value })} className="rounded-lg border border-zinc-700 bg-zinc-950 px-3 py-2 text-sm text-zinc-100" />
            <input placeholder="小冰道具库链接" value={form.prop_table_url} onChange={e => setForm({ ...form, prop_table_url: e.target.value })} className="rounded-lg border border-zinc-700 bg-zinc-950 px-3 py-2 text-sm text-zinc-100" />
            <div className="flex items-center gap-2">
              <span className="text-xs text-zinc-400">集数范围</span>
              <input type="number" min="1" value={form.ep_start} onChange={e => setForm({ ...form, ep_start: e.target.value })} className="w-20 rounded-lg border border-zinc-700 bg-zinc-950 px-2 py-2 text-sm text-zinc-100" />
              <span className="text-zinc-500">至</span>
              <input type="number" min="1" value={form.ep_end} onChange={e => setForm({ ...form, ep_end: e.target.value })} className="w-20 rounded-lg border border-zinc-700 bg-zinc-950 px-2 py-2 text-sm text-zinc-100" />
            </div>
          </div>
          <div className="flex items-center justify-end gap-3">
            <button type="button" onClick={() => setShowCreate(false)} className="rounded-lg px-4 py-2 text-xs text-zinc-400 hover:text-zinc-200">取消</button>
            <button disabled={saving} type="submit" className="flex items-center gap-1.5 rounded-lg bg-amber-500 px-4 py-2 text-xs font-semibold text-zinc-950 hover:bg-amber-400">
              <Save className="h-3.5 w-3.5" /> {saving ? '保存中...' : '确认建档'}
            </button>
          </div>
        </form>
      )}
      {msg && <div className="text-xs text-amber-400">{msg}</div>}
    </div>
  )
}
