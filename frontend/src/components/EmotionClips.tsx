/**
 * نمونه‌های صدای «هر احساس» برای یک صدای مرجع: برای هر حالت (شاد، غمگین، ...) یک ضبطِ کوتاه از همان فرد؛ MOSS-TTS لحنِ گفتار را از نمونهٔ مرجع می‌گیرد، پس این بهترین راهِ داشتنِ احساسِ واقعی است. رضایتِ مرجعِ پایه به نمونه‌ها هم می‌رسد (همان صاحبِ صدا). داده از `/api/characters/<id>/voice-refs`.
 */
import { useState } from 'react'
import { api } from '../api/client'
import { fileToBase64 } from '../lab/shared'
import { useAction, useQuery } from '../hooks'
import { useI18n } from '../i18n'
import { FilePick } from './FilePick'
import { Badge, Button, SelectField } from './ui'

export interface ClipRow {
  id: number
  emotion: string
  base: number | null
  audio_url: string | null
  duration_sec: number | null
}

/** نمونه‌های احساسِ یک مرجعِ پایه و فرمِ افزودن. */
export function EmotionClips({ characterId, baseId, clips, onChanged }: { characterId: number; baseId: number; clips: ClipRow[]; onChanged: () => void }) {
  const { t, lang, f } = useI18n()
  const act = useAction()
  const cat = useQuery<{ emotions: { key: string; fa: string; en: string }[] }>('/voice-tones')
  const [emotion, setEmotion] = useState('happy')
  const [file, setFile] = useState<File | null>(null)
  /** نامِ نمایشیِ یک احساس به زبانِ رابط. */
  const name = (k: string) => {
    const e = cat.data?.emotions.find((x) => x.key === k)
    return e ? (lang === 'en' ? e.en : e.fa) : k
  }
  const options = (cat.data?.emotions ?? []).filter((e) => e.key !== 'neutral').map((e) => ({ value: e.key, label: lang === 'en' ? e.en : e.fa }))
  /** نمونهٔ احساس را می‌فرستد. */
  const add = () =>
    act.run(async () => {
      if (!file) return
      await api.post(`/characters/${characterId}/voice-refs`, { base: baseId, emotion, audio_base64: await fileToBase64(file), filename: file.name })
      setFile(null)
      onChanged()
    }, { success: t('vt.clip_added') })
  /** یک نمونه را حذف می‌کند. */
  const del = (c: ClipRow) => act.run(async () => { await api.del(`/voice-refs/${c.id}`); onChanged() }, { success: t('vt.clip_removed') })
  return (
    <div className="stack-sm" data-testid={`emotion-clips-${baseId}`}>
      <div className="field-label">{t('vt.clips_title')}</div>
      <p className="small muted">{t('vt.clips_intro')}</p>
      {clips.length === 0 && <p className="small muted">{t('vt.clip_none')}</p>}
      {clips.map((c) => (
        <div key={c.id} className="row between" data-testid="emotion-clip">
          <span className="row"><Badge tone="primary">{name(c.emotion)}</Badge>{c.duration_sec != null && <span className="small muted">{f.duration(c.duration_sec)}</span>}</span>
          {c.audio_url && <audio controls src={c.audio_url} aria-label={name(c.emotion)} style={{ maxWidth: '16rem' }} />}
          <Button size="sm" variant="ghost" iconOnly icon="trash" aria-label={t('common.remove')} busy={act.busy} onClick={() => del(c)} />
        </div>
      ))}
      <div className="row" style={{ alignItems: 'end' }}>
        <SelectField label={t('vt.clip_emotion')} value={emotion} onChange={setEmotion} options={options} />
        <div className="field">
          <label htmlFor={`clip-file-${baseId}`}>{t('vt.clip_file')}</label>
          <FilePick key={clips.length} id={`clip-file-${baseId}`} accept="audio/*,.wav,.mp3" onPick={setFile} />
        </div>
        <Button size="sm" icon="plus" busy={act.busy} disabled={!file} onClick={add}>{t('vt.clip_add')}</Button>
      </div>
    </div>
  )
}
