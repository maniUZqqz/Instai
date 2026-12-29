/**
 * «سیستمِ پردازش» روی سایتِ وصل‌شده: وضعیتِ رایانه‌ای که کارهای سنگین را انجام می‌دهد و آنچه از آن برمی‌آید. جای صفحه‌هایی می‌نشیند که فقط روی خودِ آن رایانه معنا دارند
 * (مدل‌ها، دانلود، کارت گرافیک). داده از `/api/system/processing-pc` که از گزارشِ خودِ کارگر ساخته می‌شود.
 */
import { useQuery } from '../hooks'
import { useI18n } from '../i18n'
import { usePL } from '../pipeline/kit'
import { Badge, Card, Loading, Notice } from './ui'

interface Ability { key: string; fa: string; en: string; ready: boolean; needed: boolean }
interface Pc { name: string; online: boolean; last_seen: string | null; gpu: string; vram_total_mb: number; abilities: Ability[]; text_models: string[] }
interface Snapshot { paired: boolean; online: boolean; pcs: Pc[] }

/** کارتِ وضعیتِ سیستمِ پردازش (هر ۵ ثانیه تازه می‌شود). */
export function ProcessingPc() {
  const { f } = useI18n()
  const { L } = usePL()
  const q = useQuery<Snapshot>('/system/processing-pc', { interval: 5000 })
  const d = q.data
  return (
    <Card title={L('سیستمِ پردازش', 'Processing PC')}>
      <div className="stack" data-testid="processing-pc">
        <p className="small muted">{L('ساختنِ عکس، صدا و ویدیو روی سیستمِ پردازش انجام می‌شود. نصب و دانلودِ مدل‌ها و آزمونِ کارتِ گرافیک هم همان‌جا انجام می‌شود، نه روی سایت.',
          'Pictures, voices and videos are made on the processing PC. Models are installed and the graphics card is tested there too, not on the website.')}</p>
        {!d ? <Loading /> : !d.paired ? (
          <Notice tone="warn">{L('هنوز سیستمِ پردازشی به سایت وصل نشده است. از «آزمایشگاه»، بخشِ رایانه‌های پردازش، کدِ اتصال بگیرید.', 'No processing PC is connected yet. Get a pairing code in the Lab, under the processing computers.')}</Notice>
        ) : (
          <>
            {!d.online && <Notice tone="warn">{L('سیستمِ پردازش الان خاموش یا بی‌ارتباط است. کارها در صف می‌مانند و با روشن شدنش خودشان انجام می‌شوند.', 'The processing PC is off or unreachable. Work waits in the queue and runs by itself when it is back.')}</Notice>}
            {d.pcs.map((pc) => (
              <div key={pc.name} className="stack-sm">
                <div className="row between">
                  <span className="strong">{pc.name}</span>
                  <Badge tone={pc.online ? 'ok' : 'warn'}>{pc.online ? L('روشن و وصل', 'On and connected') : L('خاموش', 'Off')}</Badge>
                </div>
                <div className="small muted">
                  {pc.gpu && <span className="ltr">{pc.gpu}{pc.vram_total_mb ? ` · ${f.mb(pc.vram_total_mb)}` : ''} </span>}
                  {pc.last_seen && <span>{L('آخرین تماس', 'Last seen')}: {f.ago(pc.last_seen)}</span>}
                </div>
                <div className="row">
                  {pc.abilities.map((a) => <Badge key={a.key} tone={a.ready ? 'ok' : a.needed ? 'err' : 'neutral'}>{L(a.fa, a.en)}: {a.ready ? L('آماده', 'ready') : L('نیست', 'missing')}</Badge>)}
                </div>
                {pc.text_models.length > 0 && <details><summary className="small">{L('مدل‌های متنِ نصب‌شده', 'Installed text models')}</summary><div className="small ltr">{pc.text_models.join(', ')}</div></details>}
              </div>
            ))}
          </>
        )}
      </div>
    </Card>
  )
}

/** یک جمله به‌جای دکمه‌ای که روی سایت فقط رد می‌شود. */
export function OnThePc() {
  const { L } = usePL()
  return <p className="small muted" data-testid="on-the-pc">{L('این کار روی خودِ سیستمِ پردازش انجام می‌شود، نه روی سایت.', 'This is done on the processing PC itself, not on the website.')}</p>
}
