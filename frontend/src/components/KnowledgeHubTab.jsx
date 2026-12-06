import React, { useEffect, useState } from 'react'
import {
  Search,
  Sparkles,
  FileText,
  Layers,
  Cpu,
  CheckCircle2,
  Lock,
  ShieldCheck,
  Plus,
  Save,
  Trash2,
  Edit3,
  Play,
  Send,
  Loader2,
} from 'lucide-react'
import { api } from '../api'

export default function KnowledgeHubTab({
  projectId,
  segments,
  currentUser,
  onOpenAccount,
  onApplySkillToStudio,
}) {
  const [index, setIndex] = useState(null)
  const [loading, setLoading] = useState(false)
  const [accessDenied, setAccessDenied] = useState('')
  const [groupFilter, setGroupFilter] = useState('all')
  const [search, setSearch] = useState('')
  const [activeDoc, setActiveDoc] = useState(null)
  const [docLoading, setDocLoading] = useState(false)
  const [editMode, setEditMode] = useState(false)
  const [editBuffer, setEditBuffer] = useState('')

  // Admin create forms
  const [createKind, setCreateKind] = useState('') // '' | 'skill' | 'doc'
  const [newSkillId, setNewSkillId] = useState('')
  const [newTitle, setNewTitle] = useState('')
  const [newDesc, setNewDesc] = useState('')
  const [newBody, setNewBody] = useState('')

  // Admin Skill Invocation Sandbox
  const [invokeSkillId, setInvokeSkillId] = useState('')
  const [invokeInput, setInvokeInput] = useState('')
  const [invokeBusy, setInvokeBusy] = useState(false)
  const [invokeResult, setInvokeResult] = useState(null)

  const [riskSegId, setRiskSegId] = useState(segments?.[0]?.segment_id || '')
  const [customText, setCustomText] = useState('')
  const [riskResult, setRiskResult] = useState(null)
  const [riskBusy, setRiskBusy] = useState(false)
  const [statusMsg, setStatusMsg] = useState('')
  const [errMsg, setErrMsg] = useState('')

  const isAdmin = Boolean(currentUser?.is_admin || currentUser?.role === 'admin')

  async function loadIndex() {
    if (!isAdmin) {
      setIndex(null)
      setAccessDenied(
        currentUser
          ? `当前登录账号「${currentUser.display_name}」为【普通成员 Member】。「思考用到的 Skill」与「影视相关知识」仅限管理员（Admin）账号调用、修改或新增。`
          : '当前尚未登录管理员账号。「思考用到的 Skill」与「影视相关知识」受管理员权限保护，仅限管理员（Admin）调用、修改或新增。'
      )
      return
    }
    setLoading(true)
    setAccessDenied('')
    setErrMsg('')
    try {
      const res = await api('/api/knowledge/index')
      setIndex(res)
      const firstSkill =
        res?.custom_skills?.[0]?.id ||
        res?.project_skills?.[0]?.id ||
        res?.global_skills?.[0]?.id ||
        ''
      if (firstSkill && !invokeSkillId) setInvokeSkillId(firstSkill)
    } catch (err) {
      if (err.status === 401 || err.status === 403) {
        setAccessDenied(err.message || '403 Forbidden：仅管理员可调用、修改或新增思考 Skill 与影视知识库')
        setIndex(null)
      } else {
        setErrMsg(err.message)
      }
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadIndex()
  }, [currentUser?.id, currentUser?.role, currentUser?.is_admin])

  async function openDoc(path) {
    if (!isAdmin) return
    setDocLoading(true)
    setErrMsg('')
    setStatusMsg('')
    setEditMode(false)
    try {
      const res = await api(`/api/knowledge/doc?path=${encodeURIComponent(path)}`)
      setActiveDoc(res)
      setEditBuffer(res.content || '')
    } catch (err) {
      setErrMsg(`读取文档失败: ${err.message}`)
    } finally {
      setDocLoading(false)
    }
  }

  async function saveDocEdits() {
    if (!activeDoc?.path || !isAdmin) return
    setErrMsg('')
    setStatusMsg('')
    try {
      const res = await api('/api/knowledge/doc', {
        method: 'PUT',
        body: JSON.stringify({ path: activeDoc.path, content: editBuffer }),
      })
      setActiveDoc((prev) => (prev ? { ...prev, content: editBuffer, char_count: res.char_count } : prev))
      setEditMode(false)
      setStatusMsg(`管理员修改已保存并自动备份原稿（${res.backup_path || '已归档'}）`)
      loadIndex()
    } catch (err) {
      setErrMsg(`保存失败（需要管理员权限）：${err.message}`)
    }
  }

  async function handleDeleteDoc(path) {
    if (!isAdmin) return
    setErrMsg('')
    try {
      await api(`/api/knowledge/doc?path=${encodeURIComponent(path)}`, { method: 'DELETE' })
      setActiveDoc(null)
      setStatusMsg('已删除自定义思考 Skill / 影视知识文档')
      loadIndex()
    } catch (err) {
      setErrMsg(`删除失败：${err.message}`)
    }
  }

  async function submitCreate(e) {
    e.preventDefault()
    if (!isAdmin) return
    setErrMsg('')
    setStatusMsg('')
    try {
      if (createKind === 'skill') {
        const res = await api('/api/knowledge/skills', {
          method: 'POST',
          body: JSON.stringify({
            skill_id: newSkillId,
            name: newTitle,
            description: newDesc,
            content: newBody,
          }),
        })
        setStatusMsg(`已新增管理员思考 Skill「${res.name}」（${res.path}）`)
        await loadIndex()
        openDoc(res.path)
      } else {
        const res = await api('/api/knowledge/docs', {
          method: 'POST',
          body: JSON.stringify({
            title: newTitle,
            content: newBody,
            filename: newSkillId,
          }),
        })
        setStatusMsg(`已新增影视相关知识文档「${res.title}」`)
        await loadIndex()
        openDoc(res.path)
      }
      setCreateKind('')
      setNewSkillId('')
      setNewTitle('')
      setNewDesc('')
      setNewBody('')
    } catch (err) {
      setErrMsg(`新增失败（仅管理员可操作）：${err.message}`)
    }
  }

  async function runAdminSkillInvoke() {
    if (!isAdmin || !invokeSkillId) return
    setInvokeBusy(true)
    setErrMsg('')
    setInvokeResult(null)
    try {
      const res = await api('/api/knowledge/invoke-skill', {
        method: 'POST',
        body: JSON.stringify({
          skill_id: invokeSkillId,
          input_text:
            invokeInput.trim() ||
            '请基于该思考 Skill 输出雨夜落地窗男女主决裂戏的核心镜头调度与风险约束建议。',
          project_id: projectId,
        }),
      })
      setInvokeResult(res)
      setStatusMsg(`管理员已成功调用思考 Skill「${invokeSkillId}」完成推演`)
    } catch (err) {
      setErrMsg(`调用思考 Skill 失败：${err.message}`)
    } finally {
      setInvokeBusy(false)
    }
  }

  async function runRiskAnalysis(mode = 'segment') {
    if (!isAdmin) return
    setRiskBusy(true)
    setErrMsg('')
    try {
      const body =
        mode === 'custom' ? { text: customText } : { project_id: projectId, segment_id: riskSegId }
      const res = await api('/api/knowledge/analyze-risks', {
        method: 'POST',
        body: JSON.stringify(body),
      })
      setRiskResult(res)
    } catch (err) {
      setErrMsg(`风险路由调用失败: ${err.message}`)
    } finally {
      setRiskBusy(false)
    }
  }

  // NON-ADMIN LOCKED GUARD VIEW
  if (!isAdmin || accessDenied) {
    return (
      <div className="studio-panel mx-auto max-w-2xl rounded-3xl p-8 space-y-5">
        <div className="flex flex-col items-center text-center space-y-3">
          <div className="flex h-14 w-14 items-center justify-center rounded-2xl bg-blue-50 text-blue-700 shadow-xs">
            <Lock className="h-7 w-7" />
          </div>
          <div className="inline-flex items-center gap-1.5 rounded-full bg-amber-100 px-3 py-1 text-[11px] font-bold text-amber-900">
            RBAC 权限拦截 · 仅限管理员 (Admin)
          </div>
          <h2 className="text-base font-extrabold text-slate-900">
            思考用到的 Skill &amp; 影视相关知识库（管理员专属锁）
          </h2>
          <p className="max-w-lg text-xs leading-relaxed text-slate-600">{accessDenied}</p>
        </div>

        {/* Disabled Controls Preview */}
        <div className="surface-recessed rounded-2xl p-4 space-y-2.5 text-xs">
          <div className="font-semibold text-slate-700">已受管理员权限保护的操作项（非管理员禁止调用 / 修改 / 新增）：</div>
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              disabled
              className="btn-ceramic flex cursor-not-allowed items-center gap-1.5 rounded-xl px-3 py-2 opacity-50"
            >
              <Lock className="h-3.5 w-3.5" /> 调用思考 Skill 推演（已锁定）
            </button>
            <button
              type="button"
              disabled
              className="btn-ceramic flex cursor-not-allowed items-center gap-1.5 rounded-xl px-3 py-2 opacity-50"
            >
              <Lock className="h-3.5 w-3.5" /> 修改既有 Skill / 影视知识（已锁定）
            </button>
            <button
              type="button"
              disabled
              className="btn-ceramic flex cursor-not-allowed items-center gap-1.5 rounded-xl px-3 py-2 opacity-50"
            >
              <Lock className="h-3.5 w-3.5" /> 新增思考 Skill &amp; 影视知识（已锁定）
            </button>
          </div>
        </div>

        <div className="flex justify-center">
          <button
            type="button"
            onClick={onOpenAccount}
            className="btn-sapphire inline-flex items-center gap-2 rounded-xl px-5 py-2.5 text-xs font-bold"
          >
            <ShieldCheck className="h-4 w-4" /> 切换或登录【管理员 Admin】账号解锁
          </button>
        </div>
      </div>
    )
  }

  const stats = index?.stats || {}
  const q = search.trim().toLowerCase()

  const rawSkills = [
    ...(index?.custom_skills || []),
    ...(index?.project_skills || []),
    ...(index?.global_skills || []),
  ]

  const allSkills = rawSkills.filter((s) => {
    if (groupFilter === 'project' && s.source_group !== 'project_migration') return false
    if (groupFilter === 'global' && s.source_group !== 'global_agents') return false
    if (groupFilter === 'custom' && s.source_group !== 'custom_admin') return false
    if (!q) return true
    return (
      s.name.toLowerCase().includes(q) ||
      s.id.toLowerCase().includes(q) ||
      (s.description || '').toLowerCase().includes(q)
    )
  })

  const filteredResearch = (index?.research_docs || []).filter((d) => {
    if (!q) return true
    return d.name.toLowerCase().includes(q) || d.title.toLowerCase().includes(q)
  })

  return (
    <div className="space-y-4">
      {/* Admin Control Header */}
      <div className="studio-panel flex flex-wrap items-center justify-between gap-3 rounded-2xl p-4">
        <div className="flex items-center gap-2.5">
          <ShieldCheck className="h-5 w-5 text-blue-600" />
          <div>
            <div className="flex items-center gap-2 text-sm font-bold text-slate-900">
              <span>思考用到的 Skill &amp; 影视相关知识库</span>
              <span className="rounded-full bg-blue-100 px-2.5 py-0.5 text-[10px] font-bold text-blue-800">
                管理员 Admin ({currentUser?.display_name}) 已解锁全量调用 / 修改 / 新增
              </span>
            </div>
            <p className="text-[11px] text-slate-500">
              仅管理员账号可在此调用核心思考 Skill、修改导演与电影学研究资产，或新增自定义思考 Skill 与影视知识。
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setCreateKind(createKind === 'skill' ? '' : 'skill')}
            className="btn-sapphire flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-semibold"
          >
            <Plus className="h-3.5 w-3.5" /> 新增思考 Skill
          </button>
          <button
            type="button"
            onClick={() => setCreateKind(createKind === 'doc' ? '' : 'doc')}
            className="btn-ceramic flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-semibold text-blue-700"
          >
            <Plus className="h-3.5 w-3.5" /> 新增影视相关知识
          </button>
        </div>
      </div>

      {statusMsg && (
        <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-xs font-medium text-emerald-800">
          {statusMsg}
        </div>
      )}
      {errMsg && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs font-medium text-rose-800">
          {errMsg}
        </div>
      )}

      {/* Admin Create Form */}
      {createKind && (
        <form onSubmit={submitCreate} className="studio-panel rounded-2xl p-5 space-y-3 text-xs">
          <div className="text-sm font-bold text-slate-900">
            {createKind === 'skill' ? '新建管理员思考 Skill (SKILL.md)' : '新建影视相关知识文档 (.md)'}
          </div>
          <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
            <input
              required
              placeholder={
                createKind === 'skill' ? 'Skill 名称（如：高张力情绪反转导演思维）' : '知识标题（如：希区柯克悬念拆镜法）'
              }
              value={newTitle}
              onChange={(e) => setNewTitle(e.target.value)}
              className="input-ceramic rounded-xl px-3 py-2"
            />
            <input
              placeholder={createKind === 'skill' ? '英文/拼音 Skill ID（可选）' : '文件名（可选）'}
              value={newSkillId}
              onChange={(e) => setNewSkillId(e.target.value)}
              className="input-ceramic rounded-xl px-3 py-2 font-mono"
            />
            {createKind === 'skill' && (
              <input
                placeholder="一句话用途描述"
                value={newDesc}
                onChange={(e) => setNewDesc(e.target.value)}
                className="input-ceramic rounded-xl px-3 py-2"
              />
            )}
          </div>
          <textarea
            required
            rows={6}
            placeholder="编写思考 Skill 推理规则、镜头语言体系或影视研究方法论..."
            value={newBody}
            onChange={(e) => setNewBody(e.target.value)}
            className="input-ceramic w-full rounded-xl p-3 font-mono text-xs"
          />
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setCreateKind('')}
              className="btn-ceramic rounded-xl px-3.5 py-2"
            >
              取消
            </button>
            <button
              type="submit"
              className="btn-sapphire flex items-center gap-1.5 rounded-xl px-4 py-2 font-semibold"
            >
              <Save className="h-3.5 w-3.5" /> 立即入库生效
            </button>
          </div>
        </form>
      )}

      {/* Admin Direct Skill Invocation Panel */}
      <div className="zx-gradient-hero rounded-2xl p-4 space-y-3 text-xs">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Sparkles className="h-4 w-4 text-blue-600" />
            <span className="text-sm font-bold text-slate-900">管理员专属：直接调用思考 Skill 推演</span>
          </div>
          <span className="rounded-full bg-white/85 px-2.5 py-0.5 font-mono text-[10px] font-bold text-blue-700">
            Admin-Only Skill Runner
          </span>
        </div>
        <div className="grid grid-cols-1 gap-2.5 md:grid-cols-12">
          <div className="md:col-span-4">
            <select
              value={invokeSkillId}
              onChange={(e) => setInvokeSkillId(e.target.value)}
              className="input-ceramic w-full rounded-xl px-3 py-2 font-mono text-xs text-blue-800"
            >
              {rawSkills.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.id} · {s.name}
                </option>
              ))}
            </select>
          </div>
          <div className="md:col-span-6">
            <input
              value={invokeInput}
              onChange={(e) => setInvokeInput(e.target.value)}
              placeholder="输入需要该思考 Skill 推演的剧情/镜头难题..."
              className="input-ceramic w-full rounded-xl px-3 py-2 text-xs"
            />
          </div>
          <div className="md:col-span-2">
            <button
              type="button"
              disabled={invokeBusy || !invokeSkillId}
              onClick={runAdminSkillInvoke}
              className="btn-sapphire flex w-full items-center justify-center gap-1.5 rounded-xl py-2 text-xs font-bold"
            >
              {invokeBusy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Play className="h-3.5 w-3.5" />}
              调用 Skill
            </button>
          </div>
        </div>

        {invokeResult && (
          <div className="rounded-xl bg-white/95 p-3 space-y-2 border border-blue-200/70">
            <div className="flex items-center justify-between">
              <span className="font-bold text-blue-900">
                Skill 推演输出（{invokeResult.skill_name || invokeSkillId}）
              </span>
              {onApplySkillToStudio && (
                <button
                  type="button"
                  onClick={() =>
                    onApplySkillToStudio(
                      invokeResult.output || invokeResult.injected_prompt || JSON.stringify(invokeResult)
                    )
                  }
                  className="btn-ceramic flex items-center gap-1 rounded-lg px-2.5 py-1 text-[11px] font-semibold text-blue-700"
                >
                  <Send className="h-3 w-3" /> 注入到极速创作台
                </button>
              )}
            </div>
            <pre className="max-h-44 overflow-auto whitespace-pre-wrap font-mono text-[11px] leading-relaxed text-slate-700">
              {invokeResult.output || invokeResult.injected_prompt || JSON.stringify(invokeResult, null, 2)}
            </pre>
          </div>
        )}
      </div>

      {/* Stats Row */}
      <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
        <div className="studio-card rounded-2xl p-3.5">
          <div className="text-[11px] text-slate-500">核心导演思考 Skill</div>
          <div className="mt-1 font-mono text-2xl font-bold tabular-nums text-blue-700">
            {stats.project_skill_count ?? '—'}
          </div>
        </div>
        <div className="studio-card rounded-2xl p-3.5">
          <div className="text-[11px] text-slate-500">管理员自定义 Skill</div>
          <div className="mt-1 font-mono text-2xl font-bold tabular-nums text-indigo-700">
            {stats.custom_skill_count ?? 0}
          </div>
        </div>
        <div className="studio-card rounded-2xl p-3.5">
          <div className="text-[11px] text-slate-500">影视与剧作知识文档</div>
          <div className="mt-1 font-mono text-2xl font-bold tabular-nums text-sky-700">
            {stats.research_doc_count ?? '—'}
          </div>
        </div>
        <div className="studio-card rounded-2xl p-3.5">
          <div className="text-[11px] text-slate-500">历史返修防线 (R01–R24)</div>
          <div className="mt-1 font-mono text-2xl font-bold tabular-nums text-rose-600">
            {stats.r_rule_count ?? '—'}
          </div>
        </div>
        <div className="studio-card rounded-2xl p-3.5">
          <div className="text-[11px] text-slate-500">知识库总容量</div>
          <div className="mt-1 font-mono text-2xl font-bold tabular-nums text-emerald-700">
            {stats.estimated_full_kb_tokens ? `${(stats.estimated_full_kb_tokens / 1000).toFixed(0)}k` : '—'}
            <span className="ml-1 text-xs font-normal text-slate-400">Tok</span>
          </div>
        </div>
      </div>

      {/* 0-Token Risk Router */}
      <div className="studio-panel rounded-2xl p-5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
              <Cpu className="h-4 w-4 text-blue-600" /> 0-Token 影视风险路由与 R 条款定向注入器
            </h2>
            <p className="mt-0.5 text-xs text-slate-500">
              扫描剧本动作/对白中的高危影视生成盲区，精准提取对应影视规范条款。
            </p>
          </div>
          {riskResult && (
            <span className="rounded-full border border-emerald-200 bg-emerald-50 px-3 py-1 text-xs font-semibold text-emerald-700">
              定向包 ~{riskResult.estimated_packet_tokens} Tok · 省 {(riskResult.estimated_saved_tokens / 1000).toFixed(1)}k Tok
            </span>
          )}
        </div>

        <div className="grid grid-cols-1 gap-2.5 md:grid-cols-2">
          <div className="flex items-center gap-2">
            <select
              value={riskSegId}
              onChange={(e) => setRiskSegId(e.target.value)}
              className="input-ceramic flex-1 rounded-lg px-3 py-2 text-xs"
            >
              {(segments || []).map((s) => (
                <option key={s.segment_id} value={s.segment_id}>
                  {s.segment_id} · {s.filename}
                </option>
              ))}
            </select>
            <button
              type="button"
              disabled={riskBusy || !riskSegId}
              onClick={() => runRiskAnalysis('segment')}
              className="btn-sapphire flex items-center gap-1.5 rounded-lg px-3.5 py-2 text-xs font-medium disabled:opacity-50"
            >
              <Sparkles className="h-3.5 w-3.5" /> 扫描集段
            </button>
          </div>

          <div className="flex items-center gap-2">
            <input
              placeholder="输入任意剧情片段（如：豪车急刹、手机屏幕特写、泼红酒...）"
              value={customText}
              onChange={(e) => setCustomText(e.target.value)}
              className="input-ceramic flex-1 rounded-lg px-3 py-2 text-xs"
            />
            <button
              type="button"
              disabled={riskBusy || !customText.trim()}
              onClick={() => runRiskAnalysis('custom')}
              className="btn-ceramic rounded-lg px-3.5 py-2 text-xs font-medium disabled:opacity-50"
            >
              测试路由
            </button>
          </div>
        </div>

        {riskResult && (
          <div className="surface-recessed rounded-xl p-4 space-y-2.5">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-xs font-medium text-slate-600">命中影视防线：</span>
              {riskResult.matched_risks?.length > 0 ? (
                riskResult.matched_risks.map((r) => (
                  <span
                    key={r.id}
                    className={`rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${
                      r.severity === 'P0'
                        ? 'border-rose-200 bg-rose-50 text-rose-700'
                        : 'border-amber-200 bg-amber-50 text-amber-800'
                    }`}
                  >
                    {r.label} ({r.r_codes.join('/')})
                  </span>
                ))
              ) : (
                <span className="flex items-center gap-1 rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-0.5 text-[11px] text-emerald-700">
                  <CheckCircle2 className="h-3 w-3" /> 常规安全场次
                </span>
              )}
            </div>
            <pre className="max-h-48 overflow-auto whitespace-pre-wrap rounded-lg border border-slate-200 bg-white p-3 font-mono text-[11px] leading-relaxed text-slate-700">
              {riskResult.injected_experience_prompt}
            </pre>
          </div>
        )}
      </div>

      {/* Browser & Admin Inline Editor */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <div className="space-y-3 lg:col-span-5">
          <div className="flex flex-wrap items-center gap-1.5">
            <div className="relative flex-1">
              <Search className="absolute left-3 top-2.5 h-3.5 w-3.5 text-slate-400" />
              <input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="检索思考 Skill 或影视知识..."
                className="input-ceramic w-full rounded-lg py-2 pl-8 pr-3 text-xs"
              />
            </div>
            {[
              { id: 'all', label: '全部 Skill' },
              { id: 'custom', label: '管理员新增' },
              { id: 'project', label: '核心思考Skill' },
              { id: 'research', label: '影视知识' },
              { id: 'rules', label: 'R01-R24' },
            ].map((f) => (
              <button
                key={f.id}
                type="button"
                onClick={() => setGroupFilter(f.id)}
                className={`rounded-lg px-2.5 py-1.5 text-xs font-medium ${
                  groupFilter === f.id ? 'btn-sapphire' : 'btn-ceramic'
                }`}
              >
                {f.label}
              </button>
            ))}
          </div>

          {loading ? (
            <div className="studio-card rounded-xl p-6 text-center text-xs text-slate-500">正在加载管理员知识索引...</div>
          ) : groupFilter === 'rules' ? (
            <div className="max-h-[500px] space-y-2 overflow-auto pr-1">
              {(index?.r_rules || []).map((r) => (
                <div key={r.code} className="studio-card rounded-xl p-3 text-xs">
                  <span
                    className={`rounded px-1.5 py-0.5 font-mono text-[10px] font-bold ${
                      r.severity === 'P0' ? 'bg-rose-50 text-rose-700' : 'bg-amber-50 text-amber-800'
                    }`}
                  >
                    {r.code} · {r.severity}
                  </span>
                  <p className="mt-1.5 text-slate-800">{r.summary}</p>
                </div>
              ))}
            </div>
          ) : groupFilter === 'research' ? (
            <div className="max-h-[500px] space-y-2 overflow-auto pr-1">
              {filteredResearch.map((doc) => (
                <button
                  key={doc.path}
                  type="button"
                  onClick={() => openDoc(doc.path)}
                  className="studio-card w-full rounded-xl p-3 text-left hover:border-blue-300"
                >
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-semibold text-slate-900">{doc.title}</span>
                    <span className="font-mono text-[10px] text-slate-400">
                      {(doc.char_count / 1000).toFixed(1)}k字
                    </span>
                  </div>
                  <div className="mt-1 truncate font-mono text-[11px] text-slate-500">{doc.relative_path}</div>
                </button>
              ))}
            </div>
          ) : (
            <div className="max-h-[500px] space-y-2 overflow-auto pr-1">
              {allSkills.map((s) => (
                <div key={s.skill_md_path} className="studio-card rounded-xl p-3.5">
                  <div className="flex items-center justify-between gap-2">
                    <button
                      type="button"
                      onClick={() => openDoc(s.skill_md_path)}
                      className="flex items-center gap-2 text-left"
                    >
                      <Layers className="h-3.5 w-3.5 text-blue-600" />
                      <span className="text-xs font-semibold text-slate-900 hover:text-blue-700">{s.id}</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => setInvokeSkillId(s.id)}
                      className="rounded bg-blue-50 px-2 py-0.5 text-[10px] font-semibold text-blue-700 hover:bg-blue-100"
                    >
                      选入调用器
                    </button>
                  </div>
                  <p className="mt-1 line-clamp-2 text-[11px] text-slate-500">{s.description}</p>
                  {s.references?.length > 0 && (
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      {s.references.map((rf) => (
                        <button
                          key={rf.path}
                          type="button"
                          onClick={() => openDoc(rf.path)}
                          className="rounded border border-slate-200 bg-slate-50 px-2 py-0.5 text-[10px] text-slate-600 hover:border-blue-300 hover:text-blue-700"
                        >
                          <FileText className="mr-1 inline h-2.5 w-2.5" />
                          {rf.name}
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="lg:col-span-7">
          <div className="studio-panel rounded-2xl p-5">
            {docLoading ? (
              <div className="py-20 text-center text-xs text-slate-400">正在读取文档...</div>
            ) : activeDoc ? (
              <div className="space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
                  <div className="min-w-0">
                    <div className="text-sm font-bold text-slate-900">{activeDoc.title}</div>
                    <div className="mt-0.5 truncate font-mono text-[10px] text-slate-400">{activeDoc.path}</div>
                  </div>
                  <div className="flex items-center gap-1.5">
                    {onApplySkillToStudio && (
                      <button
                        type="button"
                        onClick={() => onApplySkillToStudio(activeDoc.content?.slice(0, 2400) || '')}
                        className="btn-ceramic flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-xs font-semibold text-blue-700"
                      >
                        <Send className="h-3 w-3" /> 注入创作台
                      </button>
                    )}
                    {!editMode ? (
                      <button
                        type="button"
                        onClick={() => setEditMode(true)}
                        className="btn-sapphire flex items-center gap-1 rounded-lg px-3 py-1.5 text-xs font-semibold"
                      >
                        <Edit3 className="h-3.5 w-3.5" /> 在线编辑
                      </button>
                    ) : (
                      <>
                        <button
                          type="button"
                          onClick={() => {
                            setEditMode(false)
                            setEditBuffer(activeDoc.content)
                          }}
                          className="btn-ceramic rounded-lg px-2.5 py-1.5 text-xs"
                        >
                          取消
                        </button>
                        <button
                          type="button"
                          onClick={saveDocEdits}
                          className="btn-sapphire flex items-center gap-1 rounded-lg px-3 py-1.5 text-xs font-semibold"
                        >
                          <Save className="h-3.5 w-3.5" /> 保存修改
                        </button>
                      </>
                    )}
                    {activeDoc.path?.includes('custom_knowledge') && (
                      <button
                        type="button"
                        onClick={() => handleDeleteDoc(activeDoc.path)}
                        className="rounded-lg border border-rose-200 bg-rose-50 p-1.5 text-rose-600 hover:bg-rose-100"
                        title="删除自定义文档"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    )}
                  </div>
                </div>

                {editMode ? (
                  <textarea
                    rows={20}
                    value={editBuffer}
                    onChange={(e) => setEditBuffer(e.target.value)}
                    className="input-ceramic w-full rounded-xl p-3 font-mono text-xs leading-relaxed"
                  />
                ) : (
                  <pre className="max-h-[500px] overflow-auto whitespace-pre-wrap rounded-xl border border-slate-100 bg-white/85 p-4 font-mono text-xs leading-relaxed text-slate-700">
                    {activeDoc.content}
                  </pre>
                )}
              </div>
            ) : (
              <div className="py-24 text-center text-xs text-slate-400">
                点击左侧任意「思考用到的 Skill」或「影视相关知识」进行查看、调用或管理员在线编辑
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
