import React from 'react'
import { Palette, RotateCcw, Save, X, Check, Sun, Moon, Sparkles } from 'lucide-react'
import { UI_THEME_PRESETS } from '../api'

const DESIGN_KEYWORDS = [
  'ZX 蓝白 · 光学钴蓝渐变',
  '冰晶玻璃 · 三层冰瓷抬升',
  '柔和网格光晕 · 呼吸感画布',
  '电影工作室高级感',
  '原版流体雕塑 ZX 恒定锚点',
]

export default function ThemeCustomizer({
  open,
  theme,
  onChange,
  onSaveToProfile,
  onClose,
  canSaveProfile,
}) {
  if (!open) return null

  function patchTheme(patch) {
    onChange?.({ ...theme, ...patch })
  }

  const strength = Number(theme.gradient_strength ?? 62)

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/35 p-4 backdrop-blur-sm">
      <div className="studio-panel w-full max-w-xl rounded-2xl p-5 space-y-4 max-h-[92vh] overflow-y-auto">
        <div className="flex items-center justify-between border-b border-slate-200/60 pb-3">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-blue-50 text-blue-700">
              <Palette className="h-4 w-4" />
            </div>
            <div>
              <h3 className="text-sm font-bold text-slate-900">ZX 蓝白渐变 · Design Tokens 自由调色台</h3>
              <p className="text-[11px] text-slate-500">
                保持原版 ZX 流体雕塑 Logo 不变，实时驱动 <code className="font-mono">--zx-blue-*</code> /{' '}
                <code className="font-mono">--zx-white-*</code> / <code className="font-mono">--zx-gradient-*</code>
              </p>
            </div>
          </div>
          <button type="button" onClick={onClose} className="btn-ceramic rounded-lg p-1.5" aria-label="关闭调色台">
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Canonical Design Keywords Strip */}
        <div className="surface-recessed rounded-xl p-3 space-y-1.5">
          <div className="flex items-center gap-1.5 text-[11px] font-bold text-blue-900">
            <Sparkles className="h-3.5 w-3.5 text-blue-600" /> 官方视觉规定词（DESIGN_TOKENS.md）
          </div>
          <div className="flex flex-wrap gap-1.5">
            {DESIGN_KEYWORDS.map((kw) => (
              <span
                key={kw}
                className="rounded-full border border-blue-200/80 bg-white/90 px-2.5 py-0.5 text-[10px] font-semibold text-blue-800"
              >
                {kw}
              </span>
            ))}
          </div>
        </div>

        {/* Live Gradient Preview Banner */}
        <div
          className="flex items-center justify-between rounded-xl px-4 py-3.5 text-white shadow-md"
          style={{
            background: `linear-gradient(${theme.gradient_angle ?? 135}deg, ${theme.accent_start} 0%, ${theme.accent_mid} 54%, ${theme.accent_end} 100%)`,
          }}
        >
          <div>
            <div className="text-xs font-bold tracking-wide">ZX Drama Studio · --zx-gradient-accent 实时预览</div>
            <div className="mt-0.5 font-mono text-[10px] opacity-90">
              角度 {theme.gradient_angle ?? 135}° · 浓度 {strength}% · {theme.mode === 'dark' ? 'Dark 暗色' : 'Light 冰瓷'}
            </div>
          </div>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() =>
                patchTheme({
                  preset: 'custom',
                  mode: 'light',
                  bg_tint: theme.mode === 'dark' ? '#EDF5FF' : theme.bg_tint,
                })
              }
              className={`flex items-center gap-1 rounded-lg px-2 py-1 text-[10px] font-semibold ${
                theme.mode !== 'dark' ? 'bg-white text-blue-900 shadow-xs' : 'bg-white/20 text-white'
              }`}
            >
              <Sun className="h-3 w-3" /> 蓝白亮色
            </button>
            <button
              type="button"
              onClick={() =>
                patchTheme({
                  preset: 'custom',
                  mode: 'dark',
                  bg_tint: theme.mode !== 'dark' ? '#0F1B38' : theme.bg_tint,
                })
              }
              className={`flex items-center gap-1 rounded-lg px-2 py-1 text-[10px] font-semibold ${
                theme.mode === 'dark' ? 'bg-slate-900 text-sky-200 shadow-xs' : 'bg-white/20 text-white'
              }`}
            >
              <Moon className="h-3 w-3" /> 暗色模式
            </button>
          </div>
        </div>

        {/* Presets */}
        <div className="space-y-1.5">
          <div className="text-[11px] font-semibold text-slate-600">一键切换主题预设（蓝白渐变 / 冰晶轻白 / 暗色）</div>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            {UI_THEME_PRESETS.map((p) => {
              const active = (theme.preset || theme.id) === p.id
              return (
                <button
                  key={p.id}
                  type="button"
                  onClick={() => patchTheme({ ...p, preset: p.id })}
                  className={`flex items-center justify-between rounded-xl border px-3 py-2 text-left text-xs transition ${
                    active
                      ? 'border-blue-500 bg-blue-50/80 font-semibold text-blue-900 shadow-xs'
                      : 'border-slate-200/80 bg-white/80 text-slate-700 hover:border-blue-300'
                  }`}
                >
                  <span className="flex items-center gap-2">
                    <span
                      className="h-4 w-4 shrink-0 rounded-full border border-white shadow-xs"
                      style={{
                        background: `linear-gradient(135deg, ${p.accent_start}, ${p.accent_mid}, ${p.accent_end})`,
                      }}
                    />
                    <span className="truncate">{p.name}</span>
                  </span>
                  {active && <Check className="h-3.5 w-3.5 shrink-0 text-blue-600" />}
                </button>
              )
            })}
          </div>
        </div>

        {/* Free Color Token Pickers */}
        <div className="space-y-1.5">
          <div className="text-[11px] font-semibold text-slate-600">命名色阶 Token 实时自由调色</div>
          <div className="grid grid-cols-2 gap-2.5 text-xs sm:grid-cols-4">
            {[
              { key: 'accent_start', label: '渐变起色', token: '--zx-blue-900' },
              { key: 'accent_mid', label: '核心钴蓝', token: '--zx-blue-600' },
              { key: 'accent_end', label: '天青副色', token: '--zx-blue-400' },
              { key: 'bg_tint', label: '冰瓷底调', token: '--zx-white-ice' },
            ].map((c) => (
              <div key={c.key} className="surface-recessed flex flex-col gap-1 rounded-xl p-2.5">
                <span className="text-[11px] font-semibold text-slate-700">{c.label}</span>
                <span className="font-mono text-[9px] text-blue-600">{c.token}</span>
                <div className="mt-0.5 flex items-center gap-1.5">
                  <input
                    type="color"
                    aria-label={c.label}
                    value={theme[c.key] || '#1D4ED8'}
                    onChange={(e) => patchTheme({ preset: 'custom', [c.key]: e.target.value })}
                    className="h-6 w-7 shrink-0 cursor-pointer rounded border-0 bg-transparent p-0"
                  />
                  <input
                    type="text"
                    value={theme[c.key] || ''}
                    onChange={(e) => {
                      const val = e.target.value.trim()
                      if (/^#[0-9a-fA-F]{0,6}$/.test(val)) {
                        patchTheme({ preset: 'custom', [c.key]: val })
                      }
                    }}
                    className="input-ceramic w-full rounded px-1.5 py-0.5 font-mono text-[10px]"
                  />
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Sliders: Angle + Intensity + Glass Blur */}
        <div className="grid grid-cols-1 gap-2.5 text-xs sm:grid-cols-3">
          <label className="surface-recessed rounded-xl p-3">
            <div className="flex justify-between text-[11px]">
              <span className="font-medium text-slate-600">渐变角度</span>
              <span className="font-mono font-semibold text-blue-700">{theme.gradient_angle ?? 135}°</span>
            </div>
            <input
              type="range"
              min="0"
              max="360"
              value={theme.gradient_angle ?? 135}
              onChange={(e) => patchTheme({ preset: 'custom', gradient_angle: Number(e.target.value) })}
              className="mt-1.5 w-full accent-blue-600"
            />
          </label>

          <label className="surface-recessed rounded-xl p-3">
            <div className="flex justify-between text-[11px]">
              <span className="font-medium text-slate-600">网格渐变浓度</span>
              <span className="font-mono font-semibold text-blue-700">{strength}%</span>
            </div>
            <input
              type="range"
              min="0"
              max="100"
              value={strength}
              onChange={(e) => patchTheme({ preset: 'custom', gradient_strength: Number(e.target.value) })}
              className="mt-1.5 w-full accent-blue-600"
            />
          </label>

          <label className="surface-recessed rounded-xl p-3">
            <div className="flex justify-between text-[11px]">
              <span className="font-medium text-slate-600">冰晶玻璃模糊</span>
              <span className="font-mono font-semibold text-blue-700">{theme.glass_blur ?? 24}px</span>
            </div>
            <input
              type="range"
              min="8"
              max="36"
              value={theme.glass_blur ?? 24}
              onChange={(e) => patchTheme({ preset: 'custom', glass_blur: Number(e.target.value) })}
              className="mt-1.5 w-full accent-blue-600"
            />
          </label>
        </div>

        {/* Footer Actions */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-200/60 pt-3">
          <button
            type="button"
            onClick={() => patchTheme({ ...UI_THEME_PRESETS[0], preset: UI_THEME_PRESETS[0].id })}
            className="btn-ceramic flex items-center gap-1.5 rounded-xl px-3 py-1.5 text-xs font-medium"
          >
            <RotateCcw className="h-3.5 w-3.5" /> 恢复默认 ZX 冰瓷蓝白
          </button>
          <div className="flex items-center gap-2">
            {canSaveProfile && (
              <button
                type="button"
                onClick={onSaveToProfile}
                className="btn-sapphire flex items-center gap-1.5 rounded-xl px-3.5 py-1.5 text-xs font-semibold"
              >
                <Save className="h-3.5 w-3.5" /> 保存配色到当前账号
              </button>
            )}
            <button
              type="button"
              onClick={onClose}
              className="btn-ceramic rounded-xl px-3.5 py-1.5 text-xs font-semibold"
            >
              完成应用
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}
