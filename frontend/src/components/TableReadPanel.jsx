import React, { useEffect, useState } from 'react'
import {
  Volume2,
  Loader2,
  Download,
  Save,
  CheckCircle2,
  AlertTriangle,
  XCircle,
  Sparkles,
  Clock,
  RefreshCw,
  Mic,
} from 'lucide-react'
import {
  audioUrl,
  fetchSegmentTableRead,
  generateSegmentTableRead,
  saveProjectVoiceCast,
  triggerBrowserDownload,
} from '../api'

const VOICE_TYPE_BADGE = {
  同期: 'border-blue-200 bg-blue-50 text-blue-700',
  画外同期: 'border-sky-200 bg-sky-50 text-sky-700',
  心声: 'border-violet-200 bg-violet-50 text-violet-700',
  旁白: 'border-indigo-200 bg-indigo-50 text-indigo-700',
  电话: 'border-amber-200 bg-amber-50 text-amber-800',
  录音: 'border-amber-200 bg-amber-50 text-amber-800',
  广播: 'border-slate-200 bg-slate-100 text-slate-700',
  电视: 'border-slate-200 bg-slate-100 text-slate-700',
}

const MODE_LABELS = {
  single_speaker: '单角色原声合成 (WAV)',
  native_multi_speaker: '双角色原生多声道对话合成 (WAV)',
  stitched_multi_speaker: '多角色/定制声线分段拼接合成 (24kHz PCM → WAV)',
}

export default function TableReadPanel({ projectId, segmentId, contentRevision = 0 }) {
  const [info, setInfo] = useState(null)
  const [loading, setLoading] = useState(false)
  const [synthesizing, setSynthesizing] = useState(false)
  const [savingCast, setSavingCast] = useState(false)
  const [model, setModel] = useState('gemini-3.8-flash-tts')
  const [pauseMs, setPauseMs] = useState(220)
  const [voiceMap, setVoiceMap] = useState({})
  const [customVoiceInputs, setCustomVoiceInputs] = useState({})
  const [styleOverrides, setStyleOverrides] = useState({})
  const [activeTake, setActiveTake] = useState(null)
  const [msg, setMsg] = useState('')
  const [errMsg, setErrMsg] = useState('')

  async function loadInfo() {
    if (!projectId || !segmentId) return
    setLoading(true)
    setErrMsg('')
    try {
      const res = await fetchSegmentTableRead(projectId, segmentId)
      setInfo(res)
      const nextVoiceMap = {}
      const nextCustom = {}
      const prebuiltSet = new Set((res.tts_status?.voices || []).map((v) => v.id))
      for (const spk of res.speakers || []) {
        const v = spk.voice || 'Kore'
        nextVoiceMap[spk.speaker] = v
        if (!prebuiltSet.has(v)) {
          nextCustom[spk.speaker] = v
        }
      }
      setVoiceMap(nextVoiceMap)
      setCustomVoiceInputs(nextCustom)
      const nextStyles = {}
      for (const t of res.turns || []) {
        nextStyles[String(t.index)] = t.suggested_style || ''
      }
      setStyleOverrides(nextStyles)
      setActiveTake(res.latest_take || null)
    } catch (err) {
      setErrMsg(`加载对白试听信息失败：${err.message}`)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    setMsg('')
    setErrMsg('')
    loadInfo()
  }, [projectId, segmentId, contentRevision])

  async function handleSaveCast() {
    if (!projectId) return
    setSavingCast(true)
    setErrMsg('')
    setMsg('')
    try {
      await saveProjectVoiceCast(projectId, voiceMap)
      setMsg('已保存全剧角色声线配音表（后续集段将自动沿用相同声线）')
    } catch (err) {
      setErrMsg(`保存配音表失败：${err.message}`)
    } finally {
      setSavingCast(false)
    }
  }

  async function handleSynthesize() {
    if (!projectId || !segmentId) return
    setSynthesizing(true)
    setErrMsg('')
    setMsg('')
    try {
      const res = await generateSegmentTableRead(projectId, segmentId, {
        model,
        voice_map: voiceMap,
        style_overrides: styleOverrides,
        pause_ms: Number(pauseMs) || 220,
        target_duration_seconds: 30.0,
        save_voice_cast: true,
      })
      const rec = res.record
      setActiveTake(rec)
      setInfo((prev) =>
        prev
          ? {
              ...prev,
              latest_take: rec,
              takes: res.takes || [rec, ...(prev.takes || [])],
            }
          : prev
      )
      setMsg(
        `Gemini 3.8 TTS 对白试听生成完成：实测 ${rec.duration_seconds}s / 30.00s（${rec.budget?.verdict || ''}）`
      )
    } catch (err) {
      setErrMsg(`生成失败：${err.message}`)
    } finally {
      setSynthesizing(false)
    }
  }

  if (loading && !info) {
    return (
      <div className="flex items-center gap-2 rounded-xl border border-slate-200 bg-slate-50 p-6 text-xs text-slate-600">
        <Loader2 className="h-4 w-4 animate-spin text-blue-600" />
        正在解析 {segmentId} 角色对白与声型标签...
      </div>
    )
  }

  const voices = info?.tts_status?.voices || []
  const prebuiltSet = new Set(voices.map((v) => v.id))
  const models = info?.tts_status?.models || []
  const speakers = info?.speakers || []
  const turns = info?.turns || []
  const takes = info?.takes || []
  const configured = Boolean(info?.tts_status?.configured)
  const budget = activeTake?.budget

  return (
    <div className="space-y-4">
      {/* Top Control Header */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-blue-200/80 bg-blue-50/50 p-4">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="flex items-center gap-1.5 text-sm font-semibold text-slate-900">
              <Volume2 className="h-4 w-4 text-blue-600" />
              多角色对白试听与 30 秒节奏校准
            </span>
            <span className="rounded-full border border-blue-200 bg-white px-2 py-0.5 font-mono text-[10px] font-semibold text-blue-700">
              Gemini 3.8 TTS · Interactions API
            </span>
            {configured ? (
              <span className="flex items-center gap-1 rounded-full border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-[10px] font-semibold text-emerald-700">
                <CheckCircle2 className="h-3 w-3" /> API 已就绪 ({info?.tts_status?.source})
              </span>
            ) : (
              <span className="flex items-center gap-1 rounded-full border border-amber-200 bg-amber-50 px-2 py-0.5 text-[10px] font-semibold text-amber-800">
                <AlertTriangle className="h-3 w-3" /> 未配置 Gemini API Key
              </span>
            )}
          </div>
          <p className="text-[11px] text-slate-600">
            自动提取本段 {turns.length} 句原声台词（{speakers.length} 位角色 · {info?.total_english_words || 0} 英文词 · 预估念白 ≈ {info?.estimated_spoken_seconds || 0}s），支持 1–2 人原生对话合成及 3+ 人/定制声线自动拼接。
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            value={model}
            onChange={(e) => setModel(e.target.value)}
            className="input-ceramic rounded-lg px-2.5 py-1.5 text-xs text-slate-700"
            title="选择 Gemini 3.8 TTS 模型"
          >
            {models.map((m) => (
              <option key={m.id} value={m.id}>
                {m.label}
              </option>
            ))}
          </select>
          <button
            type="button"
            onClick={loadInfo}
            disabled={loading || synthesizing}
            className="btn-ceramic rounded-lg p-1.5"
            title="重新解析本段台词"
          >
            <RefreshCw className={`h-3.5 w-3.5 text-slate-600 ${loading ? 'animate-spin' : ''}`} />
          </button>
          <button
            type="button"
            disabled={synthesizing || turns.length === 0}
            onClick={handleSynthesize}
            className="btn-sapphire flex items-center gap-1.5 rounded-xl px-4 py-1.5 text-xs font-semibold disabled:opacity-50"
          >
            {synthesizing ? (
              <>
                <Loader2 className="h-3.5 w-3.5 animate-spin" /> 正在合成 WAV...
              </>
            ) : (
              <>
                <Sparkles className="h-3.5 w-3.5" /> 生成对白试听 (WAV)
              </>
            )}
          </button>
        </div>
      </div>

      {msg && (
        <div className="flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-3.5 py-2 text-xs text-emerald-800">
          <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" /> {msg}
        </div>
      )}
      {errMsg && (
        <div className="flex items-center gap-2 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2 text-xs text-rose-800">
          <XCircle className="h-4 w-4 shrink-0 text-rose-600" /> {errMsg}
        </div>
      )}

      {/* Audio Player + 30.00s Spoken Pacing Budget Gauge */}
      {activeTake && (
        <div className="studio-card rounded-xl p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              <span className="rounded-md bg-blue-600 px-2 py-0.5 font-mono text-[11px] font-bold text-white">
                {activeTake.segment_id}
              </span>
              <span className="font-mono text-xs font-semibold text-slate-800">
                {activeTake.duration_seconds?.toFixed?.(2) ?? activeTake.duration_seconds}s / 30.00s
              </span>
              <span className="rounded-full border border-slate-200 bg-slate-50 px-2 py-0.5 text-[10px] text-slate-600">
                {MODE_LABELS[activeTake.synthesis_mode] || activeTake.synthesis_mode}
              </span>
              <span className="font-mono text-[10px] text-slate-400">
                {activeTake.model} · {activeTake.sample_rate || 24000}Hz
              </span>
            </div>

            <div className="flex items-center gap-2">
              {takes.length > 1 && (
                <select
                  value={activeTake.audio_path}
                  onChange={(e) => {
                    const found = takes.find((t) => t.audio_path === e.target.value)
                    if (found) setActiveTake(found)
                  }}
                  className="input-ceramic rounded-lg px-2 py-1 font-mono text-[11px] text-slate-700"
                >
                  {takes.map((tk, i) => (
                    <option key={tk.audio_path} value={tk.audio_path}>
                      Take #{takes.length - i} · {tk.duration_seconds}s ({tk.created_at?.slice(11, 19)})
                    </option>
                  ))}
                </select>
              )}
              <button
                type="button"
                onClick={() => triggerBrowserDownload(audioUrl(activeTake.audio_path))}
                className="btn-ceramic flex items-center gap-1 rounded-lg px-2.5 py-1 text-xs font-medium"
              >
                <Download className="h-3.5 w-3.5 text-blue-600" /> 下载 .wav
              </button>
            </div>
          </div>

          <audio
            key={activeTake.audio_path}
            controls
            preload="metadata"
            src={audioUrl(activeTake.audio_path)}
            className="w-full h-10"
          />

          {budget && (
            <div className="space-y-1.5">
              <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
                <span
                  className={`font-semibold ${
                    budget.status === 'over_budget'
                      ? 'text-rose-700'
                      : budget.status === 'tight'
                      ? 'text-amber-700'
                      : 'text-emerald-700'
                  }`}
                >
                  {budget.verdict}
                </span>
                <span className="font-mono text-slate-500 tabular-nums">
                  对白占比 {budget.budget_percent}% · 剩余留白 {budget.headroom_seconds}s
                </span>
              </div>
              <div className="h-2 w-full overflow-hidden rounded-full bg-slate-100">
                <div
                  style={{ width: `${Math.min(100, Math.max(2, budget.budget_percent || 0))}%` }}
                  className={`h-full rounded-full transition-all ${
                    budget.status === 'over_budget'
                      ? 'bg-rose-500'
                      : budget.status === 'tight'
                      ? 'bg-amber-500'
                      : 'bg-emerald-500'
                  }`}
                />
              </div>
            </div>
          )}
        </div>
      )}

      {turns.length === 0 ? (
        <div className="rounded-xl border border-slate-200 bg-slate-50 p-6 text-center text-xs text-slate-500">
          当前集段未检出标准起音标签（<code>&lt;角色&gt;（同期，...）{'{台词}'}</code>）。若为纯动作/空镜段落则无需对白试听；若含台词但缺少尖括号，可先点击上方「0-Token 一键修格式」。
        </div>
      ) : (
        <>
          {/* Speaker Voice Casting Card */}
          <div className="surface-recessed rounded-xl p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-1.5 text-xs font-bold text-slate-800">
                <Mic className="h-3.5 w-3.5 text-blue-600" />
                角色声线分配（全剧持久化）
                {speakers.length > 2 && (
                  <span className="rounded-full border border-indigo-200 bg-indigo-50 px-2 py-0.5 text-[10px] font-medium text-indigo-700">
                    {speakers.length} 角色自动启用 24kHz PCM 拼接
                  </span>
                )}
              </div>
              <div className="flex items-center gap-2">
                {speakers.length > 2 && (
                  <label className="flex items-center gap-1 text-[11px] text-slate-600">
                    句间气口
                    <input
                      type="number"
                      min={0}
                      max={1500}
                      step={50}
                      value={pauseMs}
                      onChange={(e) => setPauseMs(e.target.value)}
                      className="input-ceramic w-16 rounded-md px-2 py-0.5 font-mono text-[11px]"
                    />
                    ms
                  </label>
                )}
                <button
                  type="button"
                  disabled={savingCast}
                  onClick={handleSaveCast}
                  className="btn-ceramic flex items-center gap-1 rounded-lg px-2.5 py-1 text-[11px] font-medium"
                >
                  {savingCast ? <Loader2 className="h-3 w-3 animate-spin" /> : <Save className="h-3 w-3 text-blue-600" />}
                  保存全剧配音表
                </button>
              </div>
            </div>

            <div className="grid grid-cols-1 gap-2.5 md:grid-cols-2">
              {speakers.map((spk) => {
                const curVoice = voiceMap[spk.speaker] || spk.voice || 'Kore'
                const isCustom = !prebuiltSet.has(curVoice)
                return (
                  <div
                    key={spk.speaker}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200/80 bg-white px-3 py-2"
                  >
                    <div className="min-w-0">
                      <div className="flex items-center gap-1.5">
                        <span className="font-mono text-xs font-bold text-slate-900">&lt;{spk.speaker}&gt;</span>
                        <span className="font-mono text-[10px] text-slate-400">
                          {spk.turn_count} 句 · {spk.english_words} 词
                        </span>
                      </div>
                      <div className="mt-0.5 flex flex-wrap gap-1">
                        {(spk.voice_types || []).map((vt) => (
                          <span
                            key={vt}
                            className={`rounded border px-1.5 py-0.2 text-[10px] ${
                              VOICE_TYPE_BADGE[vt] || 'border-slate-200 bg-slate-50 text-slate-600'
                            }`}
                          >
                            {vt}
                          </span>
                        ))}
                      </div>
                    </div>

                    <div className="flex items-center gap-1.5">
                      <select
                        value={isCustom ? '__custom__' : curVoice}
                        onChange={(e) => {
                          const val = e.target.value
                          if (val === '__custom__') {
                            const existing = customVoiceInputs[spk.speaker] || 'voice_'
                            setCustomVoiceInputs((prev) => ({ ...prev, [spk.speaker]: existing }))
                            setVoiceMap((prev) => ({ ...prev, [spk.speaker]: existing }))
                          } else {
                            setVoiceMap((prev) => ({ ...prev, [spk.speaker]: val }))
                          }
                        }}
                        className="input-ceramic rounded-lg px-2 py-1 text-xs text-slate-700"
                      >
                        {voices.map((v) => (
                          <option key={v.id} value={v.id}>
                            {v.label}
                          </option>
                        ))}
                        <option value="__custom__">自定义 Voice ID (voice_...)</option>
                      </select>
                      {isCustom && (
                        <input
                          value={customVoiceInputs[spk.speaker] ?? curVoice}
                          onChange={(e) => {
                            const v = e.target.value
                            setCustomVoiceInputs((prev) => ({ ...prev, [spk.speaker]: v }))
                            setVoiceMap((prev) => ({ ...prev, [spk.speaker]: v }))
                          }}
                          placeholder="voice_..."
                          className="input-ceramic w-28 rounded-lg px-2 py-1 font-mono text-[11px]"
                        />
                      )}
                    </div>
                  </div>
                )
              })}
            </div>
          </div>

          {/* Parsed Dialogue Turns with Editable Per-Turn speech_metadata.style */}
          <div className="space-y-2">
            <div className="flex items-center justify-between text-xs font-semibold text-slate-700">
              <span>逐句台词与演绎指令（speech_metadata.style，留空即自然原声）</span>
              <span className="font-mono text-[11px] font-normal text-slate-400">
                共 {turns.length} 句
              </span>
            </div>

            <div className="space-y-2">
              {turns.map((t) => (
                <div
                  key={t.index}
                  className="studio-card rounded-xl p-3 space-y-2 text-xs"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] font-bold text-slate-600">
                        #{t.index}
                      </span>
                      {t.shot_no !== null && t.shot_no !== undefined && (
                        <span className="flex items-center gap-1 rounded bg-blue-50 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-blue-700">
                          <Clock className="h-2.5 w-2.5" /> 镜{String(t.shot_no).padStart(2, '0')} ({t.shot_start}–{t.shot_end}s)
                        </span>
                      )}
                      <span className="font-mono font-bold text-slate-900">&lt;{t.speaker}&gt;</span>
                      <span
                        className={`rounded border px-1.5 py-0.5 text-[10px] font-medium ${
                          VOICE_TYPE_BADGE[t.voice_type] || 'border-slate-200 bg-slate-50 text-slate-600'
                        }`}
                      >
                        {t.voice_type}
                      </span>
                      <span className="font-mono text-[10px] text-slate-400">
                        声线: {voiceMap[t.speaker] || 'Kore'}
                      </span>
                    </div>

                    <div className="flex items-center gap-1.5">
                      <span className="text-[10px] text-slate-400">style:</span>
                      <input
                        value={styleOverrides[String(t.index)] ?? ''}
                        onChange={(e) =>
                          setStyleOverrides((prev) => ({
                            ...prev,
                            [String(t.index)]: e.target.value,
                          }))
                        }
                        placeholder="留空默认 / 如 whispered urgently"
                        className="input-ceramic w-52 rounded-md px-2 py-0.5 text-[11px] text-slate-700"
                      />
                    </div>
                  </div>
                  <div className="rounded-lg bg-emerald-50/60 px-2.5 py-1.5 font-mono text-xs text-emerald-950">
                    {t.text}
                  </div>
                </div>
              ))}
            </div>
          </div>
        </>
      )}
    </div>
  )
}
