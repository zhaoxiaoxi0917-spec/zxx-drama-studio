import React, { useEffect, useState } from 'react'
import { BookOpen, Search, Sparkles, FileText, Layers, Cpu, CheckCircle2 } from 'lucide-react'
import { api } from '../api'

export default function KnowledgeHubTab({ projectId, segments }) {
  const [index, setIndex] = useState(null)
  const [loading, setLoading] = useState(true)
  const [groupFilter, setGroupFilter] = useState('all')
  const [search, setSearch] = useState('')
  const [activeDoc, setActiveDoc] = useState(null)
  const [docLoading, setDocLoading] = useState(false)

  const [riskSegId, setRiskSegId] = useState(segments?.[0]?.segment_id || '')
  const [customText, setCustomText] = useState('')
  const [riskResult, setRiskResult] = useState(null)
  const [riskBusy, setRiskBusy] = useState(false)
  const [errMsg, setErrMsg] = useState('')

  useEffect(() => {
    setLoading(true)
    api('/api/knowledge/index')
      .then((res) => setIndex(res))
      .catch((err) => setErrMsg(err.message))
      .finally(() => setLoading(false))
  }, [])

  async function openDoc(path) {
    setDocLoading(true)
    setErrMsg('')
    try {
      const res = await api(`/api/knowledge/doc?path=${encodeURIComponent(path)}`)
      setActiveDoc(res)
    } catch (err) {
      setErrMsg(`读取文档失败: ${err.message}`)
    } finally {
      setDocLoading(false)
    }
  }

  async function runRiskAnalysis(mode = 'segment') {
    setRiskBusy(true)
    setErrMsg('')
    try {
      const body = mode === 'custom' ? { text: customText } : { project_id: projectId, segment_id: riskSegId }
      const res = await api('/api/knowledge/analyze-risks', {
        method: 'POST',
        body: JSON.stringify(body),
      })
      setRiskResult(res)
    } catch (err) {
      setErrMsg(`风险分析失败: ${err.message}`)
    } finally {
      setRiskBusy(false)
    }
  }

  const stats = index?.stats || {}
  const q = search.trim().toLowerCase()

  const allSkills = [
    ...(index?.project_skills || []),
    ...(index?.global_skills || []),
  ].filter((s) => {
    if (groupFilter === 'project' && s.source_group !== 'project_migration') return false
    if (groupFilter === 'global' && s.source_group !== 'global_agents') return false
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
      <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
        <div className="studio-card rounded-2xl p-3.5">
          <div className="text-[11px] text-slate-500">项目短剧技能 (01–11)</div>
          <div className="mt-1 font-mono text-2xl font-bold tabular-nums text-blue-700">{stats.project_skill_count ?? '—'}</div>
        </div>
        <div className="studio-card rounded-2xl p-3.5">
          <div className="text-[11px] text-slate-500">全局影视/资产技能</div>
          <div className="mt-1 font-mono text-2xl font-bold tabular-nums text-sky-700">{stats.global_skill_count ?? '—'}</div>
        </div>
        <div className="studio-card rounded-2xl p-3.5">
          <div className="text-[11px] text-slate-500">前期研究与导演文档</div>
          <div className="mt-1 font-mono text-2xl font-bold tabular-nums text-indigo-700">{stats.research_doc_count ?? '—'}</div>
        </div>
        <div className="studio-card rounded-2xl p-3.5">
          <div className="text-[11px] text-slate-500">历史返修防线 (R01–R24)</div>
          <div className="mt-1 font-mono text-2xl font-bold tabular-nums text-rose-600">{stats.r_rule_count ?? '—'}</div>
        </div>
        <div className="studio-card rounded-2xl p-3.5">
          <div className="text-[11px] text-slate-500">只读知识总容量</div>
          <div className="mt-1 font-mono text-2xl font-bold tabular-nums text-emerald-700">
            {stats.estimated_full_kb_tokens ? `${(stats.estimated_full_kb_tokens / 1000).toFixed(0)}k` : '—'}
            <span className="ml-1 text-xs font-normal text-slate-400">Tok</span>
          </div>
        </div>
      </div>

      {errMsg && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs text-rose-800">{errMsg}</div>
      )}

      <div className="studio-panel rounded-2xl p-5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
              <Cpu className="h-4 w-4 text-blue-600" /> 0-Token 场景风险路由与经验定向注入器
            </h2>
            <p className="mt-0.5 text-xs text-slate-500">
              开写前 0 Token 扫描剧本/对白触发项（群戏、车辆、手机UI、不可逆道具、过门轴线、内心OS），仅注入命中的 R 条款与技能要点。
            </p>
          </div>
          {riskResult && (
            <span className="rounded-full border border-emerald-200 bg-emerald-50 px-3 py-1 text-xs font-semibold text-emerald-700">
              本段仅用 ~{riskResult.estimated_packet_tokens} Tok · 省 {(riskResult.estimated_saved_tokens / 1000).toFixed(1)}k Tok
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
              <Sparkles className="h-3.5 w-3.5" /> 扫描所选集段
            </button>
          </div>

          <div className="flex items-center gap-2">
            <input
              placeholder="或输入任意剧本片段（如：豪车急刹、手机弹窗、泼红酒...）"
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
              <span className="text-xs font-medium text-slate-600">命中风险：</span>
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
                  <CheckCircle2 className="h-3 w-3" /> 常规标准场次
                </span>
              )}
            </div>
            <pre className="max-h-56 overflow-auto whitespace-pre-wrap rounded-lg border border-slate-200 bg-white p-3 font-mono text-[11px] leading-relaxed text-slate-700">
              {riskResult.injected_experience_prompt}
            </pre>
          </div>
        )}
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <div className="space-y-3 lg:col-span-5">
          <div className="flex flex-wrap items-center gap-1.5">
            <div className="relative flex-1">
              <Search className="absolute left-3 top-2.5 h-3.5 w-3.5 text-slate-400" />
              <input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="检索技能、参考手册或研究文档..."
                className="input-ceramic w-full rounded-lg pl-8 pr-3 py-2 text-xs"
              />
            </div>
            {[
              { id: 'all', label: '全部' },
              { id: 'project', label: '01-11技能' },
              { id: 'global', label: '全局技能' },
              { id: 'research', label: '前期研究' },
              { id: 'rules', label: 'R01-R24' },
            ].map((f) => (
              <button
                key={f.id}
                type="button"
                onClick={() => setGroupFilter(f.id)}
                className={`rounded-lg px-2.5 py-1.5 text-xs font-medium ${
                  groupFilter === f.id ? 'bg-blue-600 text-white' : 'btn-ceramic'
                }`}
              >
                {f.label}
              </button>
            ))}
          </div>

          {loading ? (
            <div className="studio-card rounded-xl p-6 text-center text-xs text-slate-500">正在加载只读知识索引...</div>
          ) : groupFilter === 'rules' ? (
            <div className="max-h-[500px] space-y-2 overflow-auto pr-1">
              {(index?.r_rules || []).map((r) => (
                <div key={r.code} className="studio-card rounded-xl p-3 text-xs">
                  <span className={`rounded px-1.5 py-0.5 font-mono text-[10px] font-bold ${r.severity === 'P0' ? 'bg-rose-50 text-rose-700' : 'bg-amber-50 text-amber-800'}`}>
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
                    <span className="font-mono text-[10px] text-slate-400">{(doc.char_count / 1000).toFixed(1)}k字</span>
                  </div>
                  <div className="mt-1 truncate font-mono text-[11px] text-slate-500">{doc.relative_path}</div>
                </button>
              ))}
            </div>
          ) : (
            <div className="max-h-[500px] space-y-2 overflow-auto pr-1">
              {allSkills.map((s) => (
                <div key={s.skill_md_path} className="studio-card rounded-xl p-3.5">
                  <button type="button" onClick={() => openDoc(s.skill_md_path)} className="text-left">
                    <div className="flex items-center gap-2">
                      <Layers className="h-3.5 w-3.5 text-blue-600" />
                      <span className="text-xs font-semibold text-slate-900 hover:text-blue-700">{s.id}</span>
                    </div>
                    <p className="mt-1 line-clamp-2 text-[11px] text-slate-500">{s.description}</p>
                  </button>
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
                <div className="flex items-center justify-between border-b border-slate-100 pb-3">
                  <div>
                    <h3 className="text-sm font-semibold text-slate-900">{activeDoc.title}</h3>
                    <p className="font-mono text-[11px] text-slate-500">{activeDoc.path}</p>
                  </div>
                  <span className="rounded bg-slate-100 px-2 py-0.5 text-[10px] text-slate-600">
                    只读 · {activeDoc.char_count.toLocaleString()} 字
                  </span>
                </div>
                <pre className="max-h-[500px] overflow-auto whitespace-pre-wrap rounded-xl border border-slate-200 bg-slate-50 p-4 font-mono text-xs leading-relaxed text-slate-800">
                  {activeDoc.content}
                </pre>
              </div>
            ) : (
              <div className="flex flex-col items-center justify-center py-24 text-center text-slate-400">
                <BookOpen className="mb-2 h-8 w-8 text-slate-300" />
                <div className="text-xs text-slate-600">点击左侧任意技能或研究文档进行查阅</div>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
