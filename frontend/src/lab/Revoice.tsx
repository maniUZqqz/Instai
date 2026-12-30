/**
 * «تغییرِ صدا»: ضبطِ گوشی یا یک فیلم به متن تبدیل می‌شود، کاربر اگر واژه‌ای غلط بود درستش می‌کند و همان حرف با صدای دیگری، سرِ همان زمان‌ها، گفته می‌شود.
 * داده از `/api/revoice` (production/api_revoice.py)؛ هم‌تراز با صفحهٔ «تغییرِ صدا»ی NMarketing.
 */
import { useEffect, useMemo, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api, ApiError } from '../api/client'
import type { Job, VoiceOption } from '../api/types'
import { ErrorText, JobView } from '../components/domain'
import { HeardLine, type Heard } from '../components/HeardLine'
import { TonePicker, type ToneValue } from '../components/TonePicker'
import { AreaField, Async, Badge, Button, Card, CardSkeletons, Notice, PageHead, SelectField, SwitchField } from '../components/ui'
import { useJobRunner, useQuery, useTitle } from '../hooks'
import { currentLang, translate, useI18n } from '../i18n'
import type { WarningText } from './api'
import { licenceTone } from './shared'
import { useL } from './useL'
import './lab.css'

/** یک جملهٔ شنیده‌شده با زمانش (ثانیه). */
interface Line { start: number; end: number; text: string }
interface Said { lines: Line[]; more: number; language: string }
interface Source { asset_id: number; url: string; seconds: number; name: string; said?: Said | null }
interface Made {
  asset_id: number
  url: string
  seconds: number
  source: number
  name: string
  engine: string
  voice: string
  label: string
  licence?: { badge: string; commercial: string; warning?: string | null; warning_text?: WarningText | null } | null
  late: number
  heard: Heard | null
}
interface Payload {
  sources: Source[]
  results: Made[]
  references: { id: number; label: string; character: string; language: string }[]
  limits: { bytes: number; seconds: number; line_chars: number }
}

/** عقب‌افتادنی که در فیلم به چشم می‌آید (ثانیه). */
const LATE = 0.6
const ACCEPT = 'audio/*,video/mp4,video/webm,.m4a,.opus,.amr,.3gp,.caf,.mov,.mkv'

/** ضبط را با همان نامِ خودش می‌فرستد؛ پاسخ کارِ «به متن تبدیل کن» است. */
async function sendRecording(file: File, language: string): Promise<{ job: Job }> {
  const fd = new FormData()
  fd.append('file', file)
  fd.append('language', language)
  const res = await fetch('/api/revoice', { method: 'POST', body: fd, headers: { 'X-Lang': currentLang() } })
  const data = (await res.json().catch(() => null)) as { job?: Job; error?: { code?: string; message?: string } } | null
  if (!res.ok || !data?.job) throw new ApiError(data?.error?.code ?? 'error', data?.error?.message ?? translate('error.generic'), res.status)
  return { job: data.job }
}

/** کارتِ یک صدای ساخته‌شده: پخش، دانلود و آنچه برنامه دربارهٔ آن فهمیده است. */
function MadeCard({ made, voiceName }: { made: Made; voiceName: string }) {
  const { s, f, lang } = useL()
  const warning = made.licence?.warning_text ? made.licence.warning_text[lang] || made.licence.warning_text.en : ''
  return (
    <li className="card flat stack-sm" data-testid="revoice-made">
      <div className="row between">
        <span className="strong">{made.name}</span>
        <span className="small muted">{voiceName}</span>
      </div>
      <audio controls src={made.url} aria-label={s('rv.made_audio')} style={{ width: '100%' }} />
      <HeardLine heard={made.heard} />
      {made.late >= LATE && <Notice tone="warn">{s('rv.late', { n: f.num(Math.round(made.late * 10) / 10) })}</Notice>}
      <div className="row between">
        {made.licence && <Badge tone={licenceTone(made.licence.commercial)}>{made.licence.badge}</Badge>}
        <a className="btn btn-sm" href={made.url} download>{s('rv.download')}</a>
      </div>
      {warning && made.licence?.commercial === 'no' && <Notice tone="warn">{warning}</Notice>}
    </li>
  )
}

/** صفحهٔ «تغییرِ صدا» در سه گام: ضبط، متن، صدای تازه. */
export default function Revoice() {
  const { s, f } = useL()
  const { t } = useI18n()
  useTitle(s('title.revoice'))
  const [params, setParams] = useSearchParams()
  const q = useQuery<Payload>('/revoice')
  const picker = useRef<HTMLInputElement>(null)
  const [language, setLanguage] = useState('fa')
  const [tooBig, setTooBig] = useState(false)
  const [texts, setTexts] = useState<Record<number, string>>({})
  const [voice, setVoice] = useState('')
  const [tone, setTone] = useState<ToneValue>({})
  const [keep, setKeep] = useState(true)
  const listen = useJobRunner<Said & { asset_id: number }>({
    onSucceeded: (j) => {
      setTexts({})
      setParams({ s: String((j.result as { asset_id: number }).asset_id) }, { replace: true })
    },
    onFinished: () => q.reload(),
  })
  const make = useJobRunner<Made>({ onFinished: () => q.reload() })

  const sources = useMemo(() => q.data?.sources ?? [], [q.data])
  const current = sources.find((x) => String(x.asset_id) === params.get('s')) ?? null
  const lines = current?.said?.lines ?? []
  const said = current?.said?.language ?? language
  const voices = useQuery<VoiceOption[]>(`/voice-options?language=${said}`)
  const options = useMemo(() => {
    const kit = (voices.data ?? []).filter((v) => v.engine === 'moss' && v.voice).map((v) => ({ value: `moss:${v.voice}`, label: v.voice_label ?? v.voice }))
    const own = (q.data?.references ?? []).map((r) => ({ value: `ref:${r.id}`, label: s('rv.own_voice', { v: r.label, c: r.character }) }))
    return [...own, ...kit]
  }, [voices.data, q.data, s])
  useEffect(() => {
    if (!voice && options.length) setVoice(options[0].value)
  }, [options, voice])

  /** نامِ خواندنیِ صدای یک نتیجه. */
  const nameOf = (m: Made) => m.label || options.find((o) => o.value === `moss:${m.voice}`)?.label || m.voice
  /** زمانِ آغازِ جمله به شکلِ «۰:۰۷». */
  const clock = (at: number) => `${f.num(Math.floor(at / 60))}:${f.num(Math.floor((at % 60) / 10))}${f.num(Math.floor(at % 10))}`
  // فایلِ انتخاب‌شده همان لحظه فرستاده و به متن تبدیل می‌شود، بی دکمهٔ دیگر
  const pick = (file: File | undefined) => {
    if (picker.current) picker.current.value = ''
    if (!file) return
    const big = file.size > (q.data?.limits.bytes ?? 18 * 1024 * 1024)
    setTooBig(big)
    if (!big) void listen.start(() => sendRecording(file, language))
  }
  /** جمله‌ها با صدای انتخاب‌شده در صفِ ساخت می‌روند. */
  const build = () => {
    if (!current) return
    const [kind, id] = [voice.slice(0, voice.indexOf(':')), voice.slice(voice.indexOf(':') + 1)]
    void make.start(() =>
      api.post(`/revoice/${current.asset_id}/change`, {
        ...(kind === 'ref' ? { reference_id: Number(id) } : { engine: kind, voice: id }),
        lines: lines.map((line, i) => ({ i, text: texts[i] ?? line.text })), keep_timing: keep, language: said,
        ...(Object.keys(tone).length ? { tone } : {}),
      }),
    )
  }
  const empty = lines.length > 0 && lines.every((line, i) => !(texts[i] ?? line.text).trim())
  const working = listen.busy || make.busy

  return (
    <div className="stack">
      <PageHead title={s('title.revoice')} crumbs={[{ label: s('lab.title'), to: '/lab' }, { label: s('title.revoice') }]} />
      <p className="muted">{s('desc.revoice')}</p>
      <Async q={q} skeleton={<CardSkeletons n={2} />}>
        {(data) => (
          <>
            <Card title={s('rv.step1')}>
              <div className="stack-sm">
                <p className="small muted">{s('rv.step1_text', { mb: Math.floor(data.limits.bytes / 1048576), min: Math.floor(data.limits.seconds / 60) })}</p>
                <div className="row">
                  <SelectField label={s('rv.language')} value={language} onChange={setLanguage} options={[{ value: 'fa', label: s('vc.lang_fa') }, { value: 'en', label: s('vc.lang_en') }]} />
                  {sources.length > 0 && (
                    <SelectField label={s('rv.earlier')} value={current ? String(current.asset_id) : ''} onChange={(v) => { setTexts({}); setParams(v ? { s: v } : {}, { replace: true }) }}
                      options={[{ value: '', label: s('rv.earlier_none') }, ...sources.map((x) => ({ value: String(x.asset_id), label: x.name }))]} />
                  )}
                </div>
                <div className="row">
                  <input ref={picker} type="file" accept={ACCEPT} hidden aria-label={s('rv.pick')} data-testid="revoice-file" onChange={(e) => pick(e.target.files?.[0])} />
                  <Button variant={current ? 'default' : 'primary'} icon="upload" busy={listen.busy} disabled={working} onClick={() => picker.current?.click()}>{s('rv.pick')}</Button>
                </div>
                {tooBig && <Notice tone="err">{s('rv.too_big', { mb: Math.floor(data.limits.bytes / 1048576) })}</Notice>}
                {listen.job && listen.busy && <JobView job={listen.job} offline={listen.offline} compact />}
                {listen.failed && listen.job && <Notice tone="err"><ErrorText text={listen.job.error || s('rv.listen_failed')} /></Notice>}
                {current && <audio controls src={current.url} aria-label={s('rv.source_audio')} style={{ width: '100%' }} />}
                {current && !current.said && !listen.busy && (
                  <div className="row">
                    <Button icon="refresh" onClick={() => void listen.start(() => api.post(`/revoice/${current.asset_id}/listen`, { language }))}>{s('rv.listen_again')}</Button>
                  </div>
                )}
              </div>
            </Card>

            {lines.length > 0 && (
              <Card title={s('rv.step2')}>
                <div className="stack-sm" data-testid="revoice-lines">
                  <p className="small muted">{s('rv.step2_text')}</p>
                  {lines.map((line, i) => (
                    <AreaField key={`${current?.asset_id}-${i}`} label={`${f.num(i + 1)} · ${clock(line.start)}`} compact rows={line.text.length > 90 ? 2 : 1} maxLength={data.limits.line_chars}
                      value={texts[i] ?? line.text} onChange={(v) => setTexts((old) => ({ ...old, [i]: v }))} />
                  ))}
                  {!!current?.said?.more && <Notice tone="warn">{s('rv.more', { n: current.said.more })}</Notice>}
                </div>
              </Card>
            )}

            {lines.length > 0 && (
              <Card title={s('rv.step3')}>
                <div className="stack-sm">
                  <SelectField label={s('vc.voice')} hint={s('rv.voice_hint')} value={voice} onChange={setVoice} options={options} data-testid="revoice-voice" />
                  <details>
                    <summary className="small">{t('vt.cast_title_short')}</summary>
                    <TonePicker inherit title={t('vt.cast_title_short')} value={tone} onChange={setTone} engine="moss" language={said} referenceId={voice.startsWith('ref:') ? Number(voice.slice(4)) : null} compact />
                  </details>
                  <SwitchField label={s('rv.keep')} hint={s(keep ? 'rv.keep_on' : 'rv.keep_off')} checked={keep} onChange={setKeep} />
                  <div className="row">
                    <Button variant="primary" icon="spark" busy={make.busy} disabled={working || empty || !voice} onClick={build} data-testid="revoice-make">{s('rv.make')}</Button>
                  </div>
                  {make.job && make.busy && <JobView job={make.job} offline={make.offline} compact />}
                  {make.failed && make.job && <Notice tone="err"><ErrorText text={make.job.error || s('vc.preview_failed')} /></Notice>}
                </div>
              </Card>
            )}

            {data.results.length > 0 && (
              <Card title={s('rv.results')}>
                <ul className="lab-refs" aria-label={s('rv.results')}>
                  {data.results.map((m) => <MadeCard key={m.asset_id} made={m} voiceName={nameOf(m)} />)}
                </ul>
              </Card>
            )}
          </>
        )}
      </Async>
    </div>
  )
}
