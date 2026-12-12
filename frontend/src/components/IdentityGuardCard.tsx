/**
 * کارتِ «هم‌خوانی با هویتِ کانال» در تبِ تولیدِ قسمت: بررسیِ قسمت با هویتِ کانال، فهرستِ موردها با دلیلِ فارسی و برای هر کدام «اصلاحِ یک‌کلیکی» (اگر ممکن است) یا «استثنا». اگر کانال هویتی ندارد هیچ‌چیز نشان نمی‌دهد. داده از `/api/episodes/<id>/identity-check`.
 */
import { api } from '../api/client'
import { useAction, useQuery } from '../hooks'
import { useI18n } from '../i18n'
import { Fold } from './Fold'
import { Badge, Button, Notice } from './ui'

interface Finding {
  id: string
  code: string
  level: 'block' | 'warn' | 'info'
  title_fa: string
  message_fa: string
  fix: { action: string; label_fa: string } | null
}
interface Report {
  enabled: boolean
  status: 'ok' | 'warn' | 'block'
  score: number
  findings: Finding[]
  dismissed: Finding[]
  strictness: string
  summary_fa: string
}

/** کارتِ هم‌خوانیِ قسمت با هویتِ کانال. `onChanged`: وقتی یک اصلاح چیزی در قسمت عوض کرد. */
export function IdentityGuardCard({ episodeId, onChanged }: { episodeId: number; onChanged?: () => void }) {
  const { t, tr, f } = useI18n()
  const act = useAction()
  const q = useQuery<Report>(`/episodes/${episodeId}/identity-check`)
  const r = q.data
  if (!r || !r.enabled) return null
  /** اصلاحِ یک‌کلیکی یا «استثنا» برای یک مورد. */
  const run = (fnd: Finding, dismiss: boolean) =>
    act.run(async () => {
      const res = await api.post<{ message_fa: string; report: Report }>(`/episodes/${episodeId}/identity-check/fix`, { finding: fnd.id, dismiss })
      q.setData(res.report)
      onChanged?.()
    }, { success: dismiss ? t('ig.dismissed') : t('ig.fixed') })
  return (
    <Fold title={t('ig.title')} open={r.status !== 'ok'} testid="identity-guard" badge={<Badge tone={r.status === 'ok' ? 'ok' : r.status === 'block' ? 'err' : 'warn'}>{r.status === 'ok' ? t('ig.ok') : t('ig.score', { n: f.num(r.score) })}</Badge>}>
      <p className="small muted">{r.summary_fa}</p>
      {r.status === 'block' && r.strictness === 'block' && <Notice tone="err">{t('ig.strict_note')}</Notice>}
      {r.findings.length === 0 ? (
        <Notice tone="ok">{t('ig.all_good')}</Notice>
      ) : (
        <ul className="stack">
          {r.findings.map((x) => (
            <li key={x.id} className={`ci-finding stack-sm ${x.level}`} data-testid={`finding-${x.code}`}>
              <div className="row between">
                <span className="strong">{x.title_fa}</span>
                <Badge tone={x.level === 'block' ? 'err' : x.level === 'warn' ? 'warn' : 'info'}>{tr('ig.level_' + x.level, x.level)}</Badge>
              </div>
              <p className="small">{x.message_fa}</p>
              <div className="row">
                {x.fix && <Button size="sm" variant="primary" icon="check" busy={act.busy} onClick={() => run(x, false)} data-testid={`fix-${x.code}`}>{x.fix.label_fa}</Button>}
                <Button size="sm" variant="ghost" busy={act.busy} onClick={() => run(x, true)} title={t('ig.dismiss_hint')}>{t('ig.dismiss')}</Button>
                {!x.fix && <span className="small muted">{t('ig.no_fix')}</span>}
              </div>
            </li>
          ))}
        </ul>
      )}
      {r.dismissed.length > 0 && <p className="small muted">{t('ig.dismissed_n', { n: f.num(r.dismissed.length) })}: {r.dismissed.map((x) => x.title_fa).join('، ')}</p>}
    </Fold>
  )
}
