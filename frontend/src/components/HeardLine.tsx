/**
 * یک خطِ ساده زیرِ نمونهٔ صدا: برنامه به گفتهٔ ساخته‌شده گوش داده و اگر واژه‌ای واضح شنیده نشده، همان را می‌گوید (هم‌معنای همین خط در NMarketing).
 */
import { useI18n } from '../i18n'

/** نتیجهٔ شنیدن که کارِ «نمونهٔ صدا» برمی‌گرداند؛ null یعنی این گفته شنیده نشده است (مدلِ شنیدن نصب نیست). */
export interface Heard { wrong: string[]; takes: number }

/** جملهٔ نتیجهٔ گوش دادن. */
export function HeardLine({ heard }: { heard?: Heard | null }) {
  const { t } = useI18n()
  if (!heard) return null
  return (
    <p className="small muted" data-testid="heard-line">
      {heard.wrong.length ? t('vt.heard_wrong', { w: heard.wrong.map((x) => `«${x}»`).join('، ') }) : t('vt.heard_ok')}
    </p>
  )
}
