import React from 'react'
import { Palette, RotateCcw, Save, X, Check } from 'lucide-react'
import { UI_THEME_PRESETS } from '../api'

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

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/35 p-4 backdrop-blur-sm">
      <div className="studio-panel w-full max-w-lg rounded-2xl p-5 space-y-4">
        <div className="flex items-center justify-between border-b border-slate-100 pb-3">
          <div className="flex items-center gap-2">
            <Palette className="h-4 w-4 text-blue-600" />
            <div>
              <h3 className="text-sm font-bold text-slate-900">ZX 蓝白渐变 UI 自由调色台</h3>
              <p className="text-[11px] text-slate-500">保持 ZX 雕塑 Logo 不变，实时自由调节界面蓝白渐变色彩与通透度</p>
            </div>
          </div>
          <button type="button" onClick={onClose} className="btn-ceramic rounded-lg p-1.5">
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Live Gradient Preview Banner */}
        <div
          className="flex items-center justify-between rounded-xl px-4 py-3 text-white shadow-md"
          style={{
            background: `linear-gradient(${theme.gradient_angle}deg, ${theme.accent_start} 0%, ${theme.accent_mid} 55%, ${theme.accent_end} 100%)`,
          }}
        >
          <div>
            <div className="text-xs font-bold tracking-wide">ZX Drama Studio · zxxdrama</div>
            <div className="text-[10px] opacity-85">实时渐变预览 · {theme.gradient_angle}°</div>
          </div>
          <span className="rounded-full bg-white/20 px-2.5 py-0.5 font-mono text-[10px] backdrop-blur">
            {theme.accent_mid}
          </span>
        </div>

        {/* Presets */}
        <div className="space-y-1.5">
          <div className="text-[11px] font-semibold text-slate-600">蓝白渐变预设主题</div>
          <div className="grid grid-cols-2 gap-2">
            {UI_THEME_PRESETS.map((p) => {
              const active = theme.preset === p.id
              return (
                <button
                  key={p.id}
                  type="button"
                  onClick={() => patchTheme({ ...p, preset: p.id })}
                  className={`flex items-center justify-between rounded-xl border px-3 py-2 text-left text-xs transition ${
                    active ? 'border-blue-500 bg-blue-50/70 font-semibold text-blue-800' : 'border-slate-200 bg-white hover:border-blue-300'
                  }`}
                >
                  <span className="flex items-center gap-2">
                    <span
                      className="h-4 w-4 rounded-full border border-white shadow-xs"
                      style={{
                        background: `linear-gradient(135deg, ${p.accent_start}, ${p.accent_mid}, ${p.accent_end})`,
                      }}
                    />
                    {p.name}
                  </span>
                  {active && <Check className="h-3.5 w-3.5 text-blue-600" />}
                </button>
              )
            })}
          </div>
        </div>

        {/* Free Color Pickers */}
        <div className="grid grid-cols-2 gap-3 text-xs sm:grid-cols-4">
          {[
            { key: 'accent_start', label: '深蓝起色' },
            { key: 'accent_mid', label: '主轴蓝调' },
            { key: 'accent_end', label: '高亮冰青' },
            { key: 'bg_tint', label: '瓷白底调' },
          ].map((c) => (
            <label key={c.key} className="surface-recessed flex flex-col gap-1.5 rounded-xl p-2.5">
              <span className="text-[11px] font-medium text-slate-600">{c.label}</span>
              <div className="flex items-center gap-2">
                <input
                  type="color"
                  value={theme[c.key] || '#1D4ED8'}
                  onChange={(e) => patchTheme({ preset: 'custom', [c.key]: e.target.value })}
                  className="h-6 w-8 cursor-pointer rounded border-0 bg-transparent"
                />
                <span className="font-mono text-[10px] text-slate-500">{theme[c.key]}</span>
              </div>
            </label>
          ))}
        </div>

        {/* Sliders */}
        <div className="grid grid-cols-1 gap-3 text-xs sm:grid-cols-2">
          <label className="surface-recessed rounded-xl p-3">
            <div className="flex justify-between text-[11px]">
              <span className="font-medium text-slate-600">渐变角度</span>
              <span className="font-mono font-semibold text-blue-700">{theme.gradient_angle}°</span>
            </div>
            <input
              type="range"
              min="0"
              max="360"
              value={theme.gradient_angle}
              onChange={(e) => patchTheme({ preset: 'custom', gradient_angle: Number(e.target.value) })}
              className="mt-1.5 w-full accent-blue-600"
            />
          </label>

          <label className="surface-recessed rounded-xl p-3">
            <div className="flex justify-between text-[11px]">
              <span className="font-medium text-slate-600">磨砂玻璃模糊度</span>
              <span className="font-mono font-semibold text-blue-700">{theme.glass_blur}px</span>
            </div>
            <input
              type="range"
              min="8"
              max="36"
              value={theme.glass_blur}
              onChange={(e) => patchTheme({ preset: 'custom', glass_blur: Number(e.target.value) })}
              className="mt-1.5 w-full accent-blue-600"
            />
          </label>
        </div>

        {/* Footer Actions */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-3">
          <button
            type="button"
            onClick={() => patchTheme({ ...UI_THEME_PRESETS[0], preset: UI_THEME_PRESETS[0].id })}
            className="btn-ceramic flex items-center gap-1.5 rounded-xl px-3 py-1.5 text-xs font-medium"
          >
            <RotateCcw className="h-3.5 w-3.5" /> 恢复 ZX 默认蓝白
          </button>
          <div className="flex items-center gap-2">
            {canSaveProfile && (
              <button
                type="button"
                onClick={onSaveToProfile}
                className="btn-sapphire flex items-center gap-1.5 rounded-xl px-3.5 py-1.5 text-xs font-semibold"
              >
                <Save className="h-3.5 w-3.5" /> 同步保存到当前账号
              </button>
            )}
            <button type="button" onClick={onClose} className="btn-ceramic rounded-xl px-3.5 py-1.5 text-xs font-medium">
              完成
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}
