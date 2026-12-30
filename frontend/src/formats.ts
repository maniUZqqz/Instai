/**
 * فرمت‌های محتوا و سبک‌ها از `/api/formats` (کشِ ماژول) برای ویزارد و کارت‌ها: `useFormats()` فهرست، نام و برچسبِ هر فرمت/سبک را می‌دهد و فن‌های مجازِ پیش‌فرض را نگه می‌دارد.
 */
import { useEffect, useState } from 'react'
import { api } from './api/client'
import type { FormatDef, Formats } from './api/types'
import { useI18n } from './i18n'

// The format registry (formats, styles, presets, notices, profile defaults, techniques) is fetched once per visit.
let cache: Promise<Formats> | null = null

/** هوکِ فرمت‌ها: `{ formats, byKey, formatLabel, styleLabel }`. */
export function useFormats() {
  const { lang } = useI18n()
  const [data, setData] = useState<Formats | undefined>()
  const [error, setError] = useState<unknown>(null)
  useEffect(() => {
    let alive = true
    cache ??= api.get<Formats>('/formats')
    cache
      .then((d) => alive && setData(d))
      .catch((e) => {
        cache = null
        if (alive) setError(e)
      })
    return () => {
      alive = false
    }
  }, [])
  /** مورد را با کلید برمی‌گرداند. */
  const byKey = (key: string): FormatDef | undefined => data?.formats.find((f) => f.key === key)
  return {
    data,
    error,
    byKey,
    // نامِ فارسیِ یک قالب (اندازه)؛ اگر شناخته نشد، متنِ جایگزین یا خودِ کلید.
    formatLabel: (key: string, fallback?: string) => {
      const f = byKey(key)
      return f ? (lang === 'fa' ? f.label_fa : f.label_en) : fallback ?? key
    },
    // نامِ فارسیِ یک سبک؛ اگر شناخته نشد، خودِ کلید.
    styleLabel: (key: string) => data?.styles.find((s) => s.key === key)?.label_fa ?? key,
  }
}

// Techniques with a render path today (mirrors instai/story/costs.py IMPLEMENTED). Others fall back to a still image with camera motion.
export const IMPLEMENTED_TECHNIQUES = ['still_kenburns', 'parallax_25d', 'puppet_2d', 'wan_i2v', 'wan_flf', 'motion_graphics', 'talking_video', 'three_d', 'action']
export const CAMERA_MOVES = ['static', 'zoom_in', 'zoom_out', 'pan_left', 'pan_right', 'pan_up', 'pan_down']
export const WEEKDAYS = ['sat', 'sun', 'mon', 'tue', 'wed', 'thu', 'fri']
export const EXPLAINER = 'concept_explainer'
export const ANIME = 'anime_whatif'
