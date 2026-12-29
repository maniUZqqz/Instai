/**
 * انتخابگرِ «لحن و احساسِ صدا»: «لحن‌های آماده» (هم‌نام با NMarketing)، حالت (۱۵ حالت)، شدت (با برچسبِ کم / متوسط / زیاد)، سرعت، زیروبمی و بلندی، توضیحِ صادقانهٔ «این موتور چه چیزی را خودش انجام می‌دهد و چه چیزی بعد از ساخت اعمال می‌شود» (برای «خودکار» جدا برای MOSS و Piper)، و دکمهٔ «نمونه» که یک جمله را با همین لحن می‌سازد. در حالتِ `inherit` (برای شخصیت، خط و نما) هر کلیدِ تنظیم‌نشده از لایهٔ بالاتر ارث می‌برد؛ `characterId` گوینده را می‌دهد تا لحن و نمونه‌های مرجعِ همان شخصیت حساب شود. داده از `/api/voice-tones` و `/api/voice-tones/plan`.
 */
import { useMemo, useState } from 'react'
import { api } from '../api/client'
import { useJobRunner, useLightMode, useQuery } from '../hooks'
import { useI18n } from '../i18n'
import { ErrorText, JobView } from './domain'
import { HeardLine, type Heard } from './HeardLine'
import { AreaField, Badge, Button, Notice } from './ui'

/** یک لحنِ کامل یا جزئی (کلیدِ نیامده = ارث از لایهٔ بالاتر). */
export interface ToneValue {
  emotion?: string
  intensity?: number
  speed?: number
  pitch?: number
  volume_db?: number
}

interface ToneCatalog {
  emotions: { key: string; fa: string; en: string; hint_fa: string; hint_en: string }[]
  presets?: { key: string; fa: string; en: string; tone: ToneValue }[]
  intensity_steps?: { key: string; fa: string; en: string; value: number }[]
  ranges: Record<string, [number, number]>
  default: Required<ToneValue>
  honest_note_fa: string
  honest_note_en: string
}
/** توضیحِ یک موتور: چه چیزی را خودش انجام می‌دهد و چه چیزی پس از ساخت. */
interface EngineHow { engine: string; native: string[]; post: string[]; uses_reference_clip: boolean; note: string }
interface ToneHow {
  tone: Required<ToneValue>
  sources: Record<string, string>
  clips: string[]
  step?: string
  how: EngineHow & { reference_supported: boolean; alternatives?: EngineHow[] }
}
/** نامِ نمایشیِ موتورها در توضیحِ «خودکار» (نامِ خاص؛ ترجمه نمی‌شود). */
const ENGINE_NAME: Record<string, string> = { moss: 'MOSS-TTS', piper: 'Piper' }
interface PreviewResult {
  heard?: Heard | null
  url: string
  engine: string
  seconds: number
  tone: { emotion: string; applied: Record<string, number | string>; skipped: Record<string, string>; reference: { emotion: string; exact: boolean } | null } | null
}

/** کلیدهای فنیِ برنامه ⇐ کلیدِ واژهٔ فارسی (برای نمایشِ «چه چیزی اعمال شد»). */
const WORD: Record<string, string> = {
  tempo: 'vt.w_speed', pitch_st: 'vt.w_pitch', gain_db: 'vt.w_volume', variation: 'vt.w_variation', pause_scale: 'vt.w_pause', bass_db: 'vt.w_color', treble_db: 'vt.w_color',
  presence_db: 'vt.w_color', squeeze: 'vt.w_squeeze', highpass_hz: 'vt.w_close',
}

/** نوارِ لغزنده با برچسب و عددِ نمایشی. */
function Slider({ id, label, value, min, max, step, onChange, shown, disabled }: { id: string; label: string; value: number; min: number; max: number; step: number; onChange: (v: number) => void; shown: string; disabled?: boolean }) {
  return (
    <div className="field tone-slider">
      <label htmlFor={id}>
        {label} <span className="muted ltr small">{shown}</span>
      </label>
      <input id={id} type="range" min={min} max={max} step={step} value={value} disabled={disabled} onChange={(e) => onChange(Number(e.target.value))} />
    </div>
  )
}

/** انتخابگرِ لحنِ صدا. `value` خالی در حالتِ `inherit` یعنی «از بالا ارث ببر». */
export function TonePicker({ value, onChange, inherit, title, engine = 'auto', language = 'fa', pageId, characterId, referenceId, sample, disabled, compact }: {
  value: ToneValue
  onChange: (v: ToneValue) => void
  /** حالتِ ارث‌بر: کلیدِ تنظیم‌نشده از لایهٔ بالاتر می‌آید و دکمهٔ «برگرد به ارث» دارد. */
  inherit?: boolean
  title?: string
  engine?: string
  language?: string
  pageId?: number
  characterId?: number
  referenceId?: number | null
  /** متنِ نمونه (پیش‌فرض یک جملهٔ کوتاه). */
  sample?: string
  disabled?: boolean
  compact?: boolean
}) {
  const { t, lang } = useI18n()
  const cat = useQuery<ToneCatalog>('/voice-tones')
  const light = useLightMode()
  const preview = useJobRunner<PreviewResult>()
  const [text, setText] = useState(sample ?? (language === 'en' ? 'Hello! Here is how this tone sounds.' : 'سلام! این هم صدای همین لحن است.'))
  const qs = useMemo(() => {
    const p = new URLSearchParams({ engine, language })
    if (pageId) p.set('page', String(pageId))
    if (characterId) p.set('character', String(characterId))
    for (const k of ['emotion', 'intensity', 'speed', 'pitch', 'volume_db'] as const) if (value[k] !== undefined) p.set(k, String(value[k]))
    return p.toString()
  }, [engine, language, pageId, characterId, value])
  const how = useQuery<ToneHow>(cat.data ? `/voice-tones/plan?${qs}` : null)
  if (!cat.data) return null
  const c = cat.data
  const full = how.data?.tone ?? c.default
  const emo = value.emotion ?? (inherit ? undefined : full.emotion)
  /** یک یا چند کلیدِ لحن را عوض می‌کند (بقیه می‌ماند). */
  const set = (patch: ToneValue) => onChange({ ...value, ...patch })
  /** مقدارِ مؤثرِ یک کلید: مقدارِ خودِ این سطح، وگرنه آنچه از لایهٔ بالاتر ارث می‌رسد. */
  const eff = (k: keyof ToneValue) => (value[k] !== undefined ? (value[k] as number) : (full[k] as number))
  const own = Object.keys(value).length > 0
  /** نمونه می‌سازد: جملهٔ نمونه را با همین لحن به صفِ کار می‌دهد. */
  const listen = () =>
    preview.start(() => api.post('/voices/preview', { engine, language, text, page_id: pageId ?? null, character_id: characterId ?? null, reference_id: referenceId ?? null, tone: value }))
  /** کلیدهای فنیِ برنامه را به واژه‌های فارسیِ بی‌تکرار تبدیل می‌کند. */
  const words = (keys: string[]) => Array.from(new Set(keys.map((k) => t(WORD[k] ?? 'vt.w_other')))).join('، ')
  /** نامِ نمایشیِ یک حالت (فارسی یا انگلیسی) از روی کلیدش؛ کلیدِ خام هرگز در جملهٔ فارسی نمی‌آید. */
  const emoName = (k: string) => { const e = c.emotions.find((x) => x.key === k); return e ? (lang === 'en' ? e.en : e.fa) : '' }
  /** برچسبِ پلهٔ شدت (کم / متوسط / زیاد) برای یک مقدار. */
  const stepName = (v: number) => {
    const st = c.intensity_steps ?? []
    const key = v < 0.45 ? 'low' : v < 0.75 ? 'medium' : 'high'
    const s = st.find((x) => x.key === key)
    return s ? (lang === 'en' ? s.en : s.fa) : ''
  }
  /** لحنِ آمادهٔ فعال (اگر حالت و شدتِ فعلی دقیقاً همان است). */
  const presetOn = (p: { tone: ToneValue }) => emo === p.tone.emotion && (p.tone.intensity === undefined || Math.abs(eff('intensity') - p.tone.intensity) < 0.01)
  const res = preview.result
  return (
    <div className="stack tone-picker" data-testid="tone-picker">
      {title && <h3 style={{ fontSize: '1rem' }}>{title}</h3>}
      {!compact && (c.presets ?? []).length > 0 && (
        <div className="stack-sm" data-testid="tone-presets">
          <div className="field-label">{t('vt.presets')}</div>
          <div className="tone-chips" role="group" aria-label={t('vt.presets')}>
            {(c.presets ?? []).map((p) => (
              <button key={p.key} type="button" className={'tone-chip' + (presetOn(p) ? ' active' : '')} aria-pressed={presetOn(p)} disabled={disabled} onClick={() => set(p.tone)}>
                {lang === 'en' ? p.en : p.fa}
              </button>
            ))}
          </div>
          <p className="small muted">{t('vt.presets_hint')}</p>
        </div>
      )}
      {inherit && (
        <div className="row small">
          {own ? <Badge tone="primary">{t('vt.own')}</Badge> : <Badge>{t('vt.inherited')}</Badge>}
          {!own && how.data && <span className="muted">{t('vt.inherited_from', { e: lang === 'en' ? c.emotions.find((x) => x.key === full.emotion)?.en ?? full.emotion : c.emotions.find((x) => x.key === full.emotion)?.fa ?? full.emotion })}</span>}
          {own && <Button size="sm" variant="ghost" icon="refresh" onClick={() => onChange({})} disabled={disabled}>{t('vt.reset')}</Button>}
        </div>
      )}
      <div className="tone-chips" role="group" aria-label={t('vt.emotion')}>
        {c.emotions.map((e) => (
          <button key={e.key} type="button" className={'tone-chip' + (emo === e.key ? ' active' : '')} aria-pressed={emo === e.key} title={lang === 'en' ? e.hint_en : e.hint_fa} disabled={disabled} onClick={() => set({ emotion: e.key })}>
            {lang === 'en' ? e.en : e.fa}
          </button>
        ))}
      </div>
      {!compact && emo && <p className="small muted">{lang === 'en' ? c.emotions.find((x) => x.key === emo)?.hint_en : c.emotions.find((x) => x.key === emo)?.hint_fa}</p>}
      <div className="grid-2">
        <Slider id={`tp-i-${engine}-${title ?? ''}`} label={t('vt.intensity')} value={eff('intensity')} min={0} max={1} step={0.05} shown={`${stepName(eff('intensity'))} · ${Math.round(eff('intensity') * 100)}%`} disabled={disabled || emo === 'neutral'} onChange={(v) => set({ intensity: v })} />
        <Slider id={`tp-s-${engine}-${title ?? ''}`} label={t('vt.speed')} value={eff('speed')} min={c.ranges.speed[0]} max={c.ranges.speed[1]} step={0.05} shown={`×${eff('speed').toFixed(2)}`} disabled={disabled} onChange={(v) => set({ speed: v })} />
        <Slider id={`tp-p-${engine}-${title ?? ''}`} label={t('vt.pitch')} value={eff('pitch')} min={c.ranges.pitch[0]} max={c.ranges.pitch[1]} step={0.5} shown={`${eff('pitch') > 0 ? '+' : ''}${eff('pitch')}`} disabled={disabled} onChange={(v) => set({ pitch: v })} />
        <Slider id={`tp-v-${engine}-${title ?? ''}`} label={t('vt.volume')} value={eff('volume_db')} min={c.ranges.volume_db[0]} max={c.ranges.volume_db[1]} step={0.5} shown={`${eff('volume_db') > 0 ? '+' : ''}${eff('volume_db')} dB`} disabled={disabled} onChange={(v) => set({ volume_db: v })} />
      </div>
      {how.data && (
        <div className="stack-sm tone-how" data-testid="tone-how">
          <p className="small">{how.data.how.note}</p>
          {how.data.how.native.length > 0 && <p className="small"><b>{t('vt.native')}:</b> {words(how.data.how.native)}</p>}
          {how.data.how.post.length > 0 && <p className="small"><b>{t('vt.post')}:</b> {words(how.data.how.post)}</p>}
          {(how.data.how.alternatives ?? []).map((a) => (
            <div key={a.engine} className="small" data-testid={`tone-alt-${a.engine}`}>
              <b>{t('vt.auto_alt', { e: ENGINE_NAME[a.engine] ?? a.engine })}:</b>{' '}
              {a.native.length > 0 && <span>{t('vt.native')}: {words(a.native)}. </span>}
              {a.post.length > 0 && <span>{t('vt.post')}: {words(a.post)}.</span>}
            </div>
          ))}
          {how.data.how.reference_supported && !how.data.how.uses_reference_clip && emo && emo !== 'neutral' && <p className="small muted">{t('vt.no_clip')}</p>}
          {how.data.how.uses_reference_clip && <Badge tone="ok">{t('vt.clip_used')}</Badge>}
        </div>
      )}
      <div className="stack-sm">
        <AreaField label={t('vt.sample_text')} compact rows={2} maxLength={400} value={text} onChange={setText} disabled={disabled} />
        <div className="row">
          <Button icon="play" busy={preview.busy} disabled={disabled || !text.trim() || light} onClick={listen}>{t('vt.listen')}</Button>
          {light && <span className="small muted">{t('vt.light')}</span>}
        </div>
        {preview.job && preview.busy && <JobView job={preview.job} offline={preview.offline} compact />}
        {preview.failed && preview.job && <Notice tone="err"><ErrorText text={preview.job.error || t('vt.preview_failed')} /></Notice>}
        {res && (
          <div className="stack-sm" data-testid="tone-sample">
            <audio controls src={res.url} aria-label={t('vt.sample_audio')} style={{ width: '100%' }} />
            <HeardLine heard={res.heard} />
            {res.tone && Object.keys(res.tone.applied).length > 0 && <p className="small muted">{t('vt.applied')}: {words(Object.keys(res.tone.applied).filter((k) => WORD[k]))}</p>}
            {res.tone && Object.keys(res.tone.skipped).length > 0 && <Notice tone="warn">{t('vt.skipped')}</Notice>}
            {res.tone?.reference && <p className="small muted">{t('vt.clip_of', { e: emoName(res.tone.reference.emotion) })}{res.tone.reference.exact ? '' : ` ${t('vt.clip_similar')}`}</p>}
          </div>
        )}
      </div>
      <p className="small muted">{lang === 'en' ? c.honest_note_en : c.honest_note_fa}</p>
    </div>
  )
}
