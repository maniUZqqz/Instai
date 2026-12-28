/** زبانهٔ «پستِ چندعکسی»: برگ‌های پیشنهادی از خودِ قسمت (جلد، حرف‌های روایت، دعوتِ آخر)، ویرایش و جابه‌جایی، ساخت، دیدن و دانلود. منطق: `instai/publishing/carousel.py`. */
import { useEffect, useState } from 'react'
import { api } from '../../api/client'
import { JobView } from '../../components/domain'
import { useConfirm } from '../../components/feedback'
import { AreaField, Async, Badge, Button, Card, CardSkeletons, ExtLink, Notice, Segmented, SelectField } from '../../components/ui'
import { useAction, useJobRunner, useQuery } from '../../hooks'
import { useI18n } from '../../i18n'

type Slide = { kind: 'cover' | 'body' | 'end'; text: string; shot: number | null }
type Spec = { size: string; look: string; slides: Slide[] }
interface State {
  spec: Spec
  saved: boolean
  pictures: { shot: number; url: string }[]
  made: { id: number; url: string }[]
  fresh: boolean
  sizes: Record<string, [number, number]>
  looks: string[]
  max_slides: number
  min_slides: number
  max_text: number
}

/** سازندهٔ پستِ چندعکسیِ یک قسمت. */
export function CarouselEditor({ episode }: { episode: number }) {
  const q = useQuery<State>(`/episodes/${episode}/carousel`)
  return (
    <Async q={q} skeleton={<CardSkeletons n={2} />}>
      {(st) => <Editor episode={episode} st={st} reload={q.reload} />}
    </Async>
  )
}

/** فرمِ برگ‌ها و نتیجه؛ نوشتهٔ ذخیره‌نشده با تازه شدنِ داده پاک نمی‌شود. */
function Editor({ episode, st, reload }: { episode: number; st: State; reload: () => void }) {
  const { t, f } = useI18n()
  const confirm = useConfirm()
  const act = useAction()
  const runner = useJobRunner({ onSucceeded: reload })
  const [spec, setSpec] = useState<Spec>(st.spec)
  const [dirty, setDirty] = useState(false)
  useEffect(() => { if (!dirty) setSpec(st.spec) }, [st, dirty])
  /** طرح را عوض می‌کند و «ذخیره‌نشده» علامت می‌زند. */
  const change = (patch: Partial<Spec>) => { setSpec((s) => ({ ...s, ...patch })); setDirty(true) }
  /** یک برگ را عوض می‌کند. */
  const edit = (i: number, patch: Partial<Slide>) => change({ slides: spec.slides.map((x, k) => (k === i ? { ...x, ...patch } : x)) })
  /** یک برگ را یک خانه بالا یا پایین می‌برد. */
  const move = (i: number, by: number) => {
    const list = [...spec.slides]
    const [x] = list.splice(i, 1)
    list.splice(i + by, 0, x)
    change({ slides: list })
  }
  /** برگِ تازه‌ای پیش از برگِ آخر می‌گذارد. */
  const add = () => {
    const at = spec.slides.length && spec.slides[spec.slides.length - 1].kind === 'end' ? spec.slides.length - 1 : spec.slides.length
    change({ slides: [...spec.slides.slice(0, at), { kind: 'body', text: '', shot: st.pictures[0]?.shot ?? null }, ...spec.slides.slice(at)] })
  }
  /** طرح را ذخیره و برگ‌ها را می‌سازد. */
  const make = () => runner.start(async () => {
    const r = await api.post<{ job?: never }>(`/episodes/${episode}/carousel`, { spec })
    setDirty(false)
    return r
  })
  /** طرحِ خودِ کاربر کنار می‌رود و از روی قسمت دوباره پیشنهاد داده می‌شود. */
  const reset = async () => {
    if (!(await confirm({ message: t('car.reset_confirm'), confirmLabel: t('car.reset') }))) return
    await act.run(async () => { await api.put(`/episodes/${episode}/carousel`, { reset: true }); setDirty(false); reload() })
  }
  const empty = spec.slides.findIndex((s) => !s.text.trim())
  const count = spec.slides.length
  const busy = runner.starting || runner.busy
  return (
    <div className="stack" data-testid="carousel">
      <Card title={t('car.title')} actions={<Button size="sm" icon="refresh" busy={act.busy} onClick={reset}>{t('car.reset')}</Button>}>
        <div className="stack">
          <p className="small muted">{t('car.intro')}</p>
          <div className="row">
            <Segmented label={t('car.look')} value={spec.look} onChange={(look) => change({ look })} options={st.looks.map((k) => ({ key: k, label: t('car.look_' + k) }))} />
            <Segmented label={t('car.size')} value={spec.size} onChange={(size) => change({ size })} options={Object.keys(st.sizes).map((k) => ({ key: k, label: t('car.size_' + k) }))} />
          </div>
          {spec.look === 'photo' && st.pictures.length === 0 && <Notice tone="warn">{t('car.no_pictures')}</Notice>}
          <ol className="car-list">
            {spec.slides.map((s, i) => {
              const pic = st.pictures.find((p) => p.shot === s.shot)
              return (
                <li key={i} className="car-row">
                  {spec.look === 'photo' && s.kind !== 'end' && (
                    <div className="car-pic">
                      {pic ? <img src={pic.url} alt="" loading="lazy" /> : <span className="small muted">{t('car.no_picture')}</span>}
                      {st.pictures.length > 1 && (
                        <SelectField label={t('car.picture')} value={String(s.shot ?? '')} onChange={(v) => edit(i, { shot: v ? Number(v) : null })}
                          options={[{ value: '', label: t('car.none') }, ...st.pictures.map((p, k) => ({ value: String(p.shot), label: t('car.picture_n', { n: f.num(k + 1) }) }))]} />
                      )}
                    </div>
                  )}
                  <AreaField className="grow" compact label={`${f.num(i + 1)} · ${t('car.kind_' + s.kind)}`} value={s.text} onChange={(text) => edit(i, { text })} dir="auto"
                    error={s.text.length > st.max_text ? t('car.long') : undefined} />
                  <div className="car-tools">
                    <Button size="sm" variant="ghost" icon="up" iconOnly aria-label={t('car.up')} disabled={i === 0} onClick={() => move(i, -1)} />
                    <Button size="sm" variant="ghost" icon="down" iconOnly aria-label={t('car.down')} disabled={i === count - 1} onClick={() => move(i, 1)} />
                    <Button size="sm" variant="ghost" icon="trash" iconOnly aria-label={t('car.remove')} disabled={count <= st.min_slides} onClick={() => change({ slides: spec.slides.filter((_, k) => k !== i) })} />
                  </div>
                </li>
              )
            })}
          </ol>
          <div className="row">
            <Button variant="primary" icon="image" busy={busy} disabled={empty >= 0} onClick={make}>{t(st.made.length ? 'car.make_again' : 'car.make')}</Button>
            <Button icon="plus" disabled={count >= st.max_slides} onClick={add}>{t('car.add')}</Button>
            <span className="small muted">{t('car.count', { n: f.num(count), max: f.num(st.max_slides) })}</span>
          </div>
          {empty >= 0 && <p className="small muted">{t('car.empty', { n: f.num(empty + 1) })}</p>}
          {runner.job && !runner.succeeded && <JobView job={runner.job} offline={runner.offline} />}
        </div>
      </Card>
      {st.made.length > 0 && (
        <Card title={t('car.result')} actions={!st.fresh || dirty ? <Badge tone="warn">{t('car.stale')}</Badge> : undefined}>
          <div className="stack">
            <div className="car-strip" data-testid="carousel-made">
              {st.made.map((m, i) => <a key={m.id} href={m.url} target="_blank" rel="noreferrer"><img src={m.url} alt={t('car.card_n', { n: f.num(i + 1) })} loading="lazy" /></a>)}
            </div>
            <div className="row">
              <ExtLink href={`/api/episodes/${episode}/carousel.zip`} download className="btn primary">{t('car.download')}</ExtLink>
              <span className="small muted">{t('car.in_package')}</span>
            </div>
          </div>
        </Card>
      )}
    </div>
  )
}
