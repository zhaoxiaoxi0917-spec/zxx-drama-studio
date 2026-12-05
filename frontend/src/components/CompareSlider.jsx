import React, { useState } from 'react'

export default function CompareSlider({
  beforeSrc,
  afterSrc,
  beforeLabel = '原底图',
  afterLabel = '新生成 / 回抓候选图',
}) {
  const [pos, setPos] = useState(50)

  if (!afterSrc && !beforeSrc) {
    return (
      <div className="surface-recessed flex h-56 items-center justify-center rounded-xl border-dashed px-4 text-center text-xs text-slate-500">
        支持三种方式上屏预览：上传本地图片、点击「小冰回抓结果图」、或配置密钥后点击「Gemini 3 本地直出」
      </div>
    )
  }

  if (!afterSrc && beforeSrc) {
    return (
      <div className="relative overflow-hidden rounded-xl border border-slate-200 bg-slate-900/95">
        <img src={beforeSrc} alt={beforeLabel} className="max-h-80 w-full object-contain" />
        <span className="absolute left-3 top-3 rounded-md bg-slate-900/80 px-2.5 py-1 text-[11px] font-medium text-white">
          {beforeLabel}（当前底图）
        </span>
      </div>
    )
  }

  if (!beforeSrc) {
    return (
      <div className="relative overflow-hidden rounded-xl border border-blue-200 bg-slate-900/95">
        <img src={afterSrc} alt={afterLabel} className="max-h-80 w-full object-contain" />
        <span className="absolute right-3 top-3 rounded-md bg-blue-600 px-2.5 py-1 text-[11px] font-semibold text-white shadow">
          {afterLabel}
        </span>
      </div>
    )
  }

  return (
    <div className="space-y-2">
      <div className="relative h-80 w-full select-none overflow-hidden rounded-xl border border-slate-200 bg-slate-950">
        <img src={afterSrc} alt={afterLabel} className="absolute inset-0 h-full w-full object-contain" />
        <div
          className="absolute inset-0 overflow-hidden"
          style={{ clipPath: `inset(0 ${100 - pos}% 0 0)` }}
        >
          <img src={beforeSrc} alt={beforeLabel} className="h-full w-full object-contain" />
        </div>
        <div
          className="pointer-events-none absolute inset-y-0 w-0.5 bg-blue-500 shadow"
          style={{ left: `${pos}%` }}
        />
        <span className="absolute left-3 top-3 rounded-md bg-slate-900/80 px-2.5 py-1 text-[11px] font-medium text-white">
          {beforeLabel}
        </span>
        <span className="absolute right-3 top-3 rounded-md bg-blue-600 px-2.5 py-1 text-[11px] font-semibold text-white">
          {afterLabel}
        </span>
      </div>
      <div className="flex items-center gap-3">
        <span className="text-[11px] font-medium text-slate-500">{beforeLabel}</span>
        <input
          type="range"
          min="0"
          max="100"
          value={pos}
          onChange={(e) => setPos(Number(e.target.value))}
          className="w-full accent-blue-600"
        />
        <span className="text-[11px] font-semibold text-blue-700">{afterLabel}</span>
      </div>
    </div>
  )
}
