/** فهرستِ صداهای یک موتورِ گویندگی، به‌جای نوشتنِ شناسهٔ صدا (تنظیمِ گویندهٔ صفحه و صدای شخصیت‌ها). داده از `/api/voice-options`. */
import type { VoiceOption } from '../api/types'
import { useQuery } from '../hooks'
import { useI18n } from '../i18n'
import { SelectField } from './ui'

/**
 * «خودکار» و «پیش‌فرض صفحه» یعنی موتورِ طبیعی (MOSS)، پس همان صداها نشان داده می‌شود. صدایی که از قبل نوشته شده و در فهرست نیست پاک نمی‌شود: خودش یک گزینه است.
 * `auto`: صدایی که برنامه از روی زن یا مرد بودنِ شخصیت گذاشته؛ در گزینهٔ خالی نامش نوشته می‌شود.
 */
export function VoiceSelect({ label, hint, engine, language, value, auto, onChange }: {
  label: string
  hint?: string
  engine: string
  language: string
  value: string
  auto?: string
  onChange: (voice: string) => void
}) {
  const { t } = useI18n()
  const q = useQuery<VoiceOption[]>(`/voice-options?language=${language || 'fa'}`)
  const wanted = !engine || engine === 'auto' ? 'moss' : engine
  const rows = (q.data ?? []).filter((v) => v.engine === wanted && v.voice)
  /** نامِ خواندنیِ یک شناسهٔ صدا؛ تا فهرست نیامده خودِ شناسه. */
  const name = (id: string) => rows.find((v) => v.voice === id)?.voice_label ?? id
  const options = [{ value: '', label: auto ? t('voice.auto', { v: name(auto) }) : t('voice.default') }, ...rows.map((v) => ({ value: v.voice, label: v.voice_label ?? v.voice }))]
  if (value && !rows.some((v) => v.voice === value)) options.push({ value, label: value })
  return <SelectField label={label} hint={hint} value={value} onChange={onChange} options={options} />
}
