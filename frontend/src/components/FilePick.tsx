/**
 * خانهٔ انتخابِ فایل به زبانِ رابط.
 *
 * نوشتهٔ خانهٔ خامِ مرورگر (`<input type="file">`) به زبانِ خودِ مرورگر است («No file chosen») و وسطِ صفحهٔ
 * فارسی انگلیسی دیده می‌شود. این‌جا ورودی پنهان است، یک دکمه به زبانِ رابط آن را باز می‌کند و نامِ فایل کنارش
 * می‌آید. همتای `components/FilePick.tsx` در پنلِ NM.
 */
import { useRef, useState } from 'react'
import { useI18n } from '../i18n'

/** دکمهٔ «انتخابِ فایل» و نامِ فایل. `id` روی دکمه می‌نشیند تا برچسبِ خانه (`htmlFor`) همان را باز کند. */
export function FilePick({ id, accept, onPick, describedBy, disabled }: { id?: string; accept?: string; onPick: (file: File | null) => void; describedBy?: string; disabled?: boolean }) {
  const { t } = useI18n()
  const input = useRef<HTMLInputElement>(null)
  const [name, setName] = useState('')
  return (
    <span className="row file-pick">
      <button id={id} type="button" className="btn" disabled={disabled} aria-describedby={describedBy} onClick={() => input.current?.click()}>{t('common.pick_file')}</button>
      <bdi className="small muted file-pick-name" aria-live="polite">{name || t('common.no_file')}</bdi>
      <input
        ref={input}
        type="file"
        accept={accept}
        disabled={disabled}
        className="sr-only"
        tabIndex={-1}
        aria-label={t('common.pick_file')}
        onChange={(e) => {
          const file = e.target.files?.[0] ?? null
          setName(file?.name ?? '')
          onPick(file)
        }}
      />
    </span>
  )
}
