/**
 * زبانهٔ «هویتِ کانال» در کارگاهِ صفحه: هدف، زمینه و مرزهایش، مخاطب، ستون‌های محتوا با سهم، سبکِ تصویر و انیمیشن، شخصیت‌ها، لحنِ صدا، ریتم، «هرگز نکن»ها و سخت‌گیریِ محافظ؛ جادوگر (پیشنهاد از دادهٔ موجود)، نسخه‌ها و بازگرداندن، نمرهٔ ثبات و فهرستِ صادقانهٔ الگوریتم. داده از `/api/pages/<id>/identity*`.
 */
import { useEffect, useMemo, useState } from 'react'
import { api } from '../../api/client'
import { useConfirm } from '../../components/feedback'
import { Fold } from '../../components/Fold'
import { StylePicker } from '../../components/StylePicker'
import { TonePicker } from '../../components/TonePicker'
import { Async, AreaField, Badge, Button, Card, CardSkeletons, Notice, NumberField, SelectField, SwitchField, TagsField, TextField } from '../../components/ui'
import { useAction, useQuery } from '../../hooks'
import { useI18n } from '../../i18n'
import { useWs } from './Workspace'

type Opt = { key: string; fa: string; en: string }
interface Pillar { key?: string; title: string; share: number; keywords: string[]; note?: string }
/** قاعدهٔ «هرگز نکن»؛ `check` و `auto_words` را سرور هنگامِ ذخیره حساب می‌کند: words = واژه‌های جست‌وجو، sentence = همهٔ `auto_words` در یک جمله، none = سنجیده نمی‌شود. */
interface NeverRule { id?: string; kind: string; text: string; words: string[]; check?: string; auto_words?: string[] }
interface Identity {
  goal: { type: string; statement: string; success: string }
  niche: { statement: string; topics_in: string[]; topics_out: string[]; keywords: string[] }
  audience: { who: string; age: string; level: string; needs: string }
  pillars: Pillar[]
  visual: { style_key: string; realism: string; palette: string[]; aspect_ratio: string; motifs: string[]; avoid: string[] }
  animation: { techniques: string[]; pace: string; hook_sec: number; notes: string }
  characters: { cast: string[]; rule: string; narrator: string }
  voice: { emotion: string; intensity: number; allowed: string[]; speed: number; follow_script: boolean; sync: boolean }
  rhythm: { per_week: number; days: string[]; time: string; length_min: number; length_max: number; tolerance_days: number }
  never: NeverRule[]
  language: { primary: string; languages: string[] }
  cta: { required: boolean; text: string }
  hashtags: { max: number; required: string[]; banned: string[] }
  guard: { strictness: string; threshold: number }
}
interface IdentityPayload {
  exists: boolean
  blank: boolean
  version: number
  data: Identity
  options: { goal_types: Opt[]; paces: Opt[]; char_rules: Opt[]; never_kinds: Opt[]; strictness: Opt[]; weekdays: string[] }
  characters: { id: number; name: string }[]
  style_name: string
}
interface Proposal { data: Identity; evidence: Record<string, string>; gaps: { field: string; message_fa: string }[]; stats: Record<string, number> }
interface Dim { key: string; label_fa: string; weight: number; score: number | null; reason_fa: string; tip_fa: string }
interface Consistency { enabled: boolean; score: number | null; band: string; band_fa: string; dims: Dim[]; n: number; preliminary: boolean; delta: number | null; summary_fa: string; advice: string[]; history: { score: number; created_at: string }[] }
interface AlgoItem { key: string; group: string; title_fa: string; why_fa: string; basis: string; basis_fa: string; status: string; detail_fa: string; how_fa: string }
interface Algo { disclaimer_fa: string; disclaimer_en: string; items: AlgoItem[]; summary: Record<string, number> }
interface VersionRow { version: number; note: string; actor: string; created_at: string; current: boolean }
interface ToneCat { emotions: { key: string; fa: string; en: string }[] }

/**
 * پیشنهادِ جادوگر را با آنچه همین حالا در فرم هست ادغام می‌کند: هر جا فرم چیزی دارد می‌ماند و فقط جاهای خالی از پیشنهاد پر می‌شوند (متن، فهرست و شیء)؛
 * وقتی کانال هنوز هویتی ندارد (`fresh`) خودِ پیشنهاد (با عددها و گزینه‌هایش) می‌آید.
 */
function mergeEmpty(cur: unknown, prop: unknown, fresh: boolean): unknown {
  if (fresh) return prop
  if (Array.isArray(cur)) return cur.length ? cur : prop
  if (cur && typeof cur === 'object' && prop && typeof prop === 'object') {
    const out: Record<string, unknown> = {}
    for (const k of Object.keys(cur as object)) out[k] = mergeEmpty((cur as Record<string, unknown>)[k], (prop as Record<string, unknown>)[k], false)
    return out
  }
  if (typeof cur === 'string') return cur.trim() ? cur : prop
  return cur
}

/** برچسبِ فارسی/انگلیسیِ یک گزینه. */
const lab = (o: Opt, lang: string) => (lang === 'en' ? o.en : o.fa)

/**
 * زیرِ هر قاعدهٔ «هرگز نکن» می‌گوید محافظ آن را چگونه می‌سنجد (بازبینیِ 0.26.0: قاعدهٔ بلندِ بی‌واژه بی‌صدا سنجیده نمی‌شد): از آخرین ذخیرهٔ همان قاعده (`saved`)؛
 * اگر قاعده تازه است یا متن/واژه‌هایش در پیش‌نویس عوض شده، می‌گوید «پس از ذخیره».
 */
function NeverStatus({ rule, saved }: { rule: NeverRule; saved?: NeverRule }) {
  const { t } = useI18n()
  if (rule.words.length > 0) return null                                        // own search words: nothing to explain
  const same = !!saved && saved.text === rule.text && saved.kind === rule.kind && JSON.stringify(saved.words) === JSON.stringify(rule.words)
  if (!same) return rule.text.trim() ? <p className="small muted">{t('ci.never_after_save')}</p> : null
  if (saved?.check === 'sentence') return <p className="small muted" data-testid="never-sentence">{t('ci.never_sentence', { w: (saved.auto_words ?? []).join('، ') })}</p>
  if (saved?.check === 'none') return <div data-testid="never-unchecked"><Notice tone="warn">{t('ci.never_unchecked')}</Notice></div>
  return null
}
/** لحنِ نوار (رنگ) از روی نمره. */
const barTone = (s: number) => (s >= 70 ? 'good' : s >= 50 ? 'watch' : 'bad')

/** زبانهٔ هویتِ کانال. */
export function IdentityTab() {
  const { t, tr, lang, f } = useI18n()
  const { page } = useWs()
  const confirm = useConfirm()
  const act = useAction()
  const q = useQuery<IdentityPayload>(`/pages/${page.id}/identity`)
  const [draft, setDraft] = useState<Identity | null>(null)
  const [note, setNote] = useState('')
  const [proposal, setProposal] = useState<Proposal | null>(null)
  const tones = useQuery<ToneCat>('/voice-tones')
  // when the saved identity changes on the server (save, restore, wizard) the local draft restarts from it
  useEffect(() => {
    if (q.data) setDraft(q.data.data)
  }, [q.data])
  const dirty = useMemo(() => !!draft && !!q.data && JSON.stringify(draft) !== JSON.stringify(q.data.data), [draft, q.data])
  /** یک بخش از هویت را در پیش‌نویس عوض می‌کند. */
  const up = <K extends keyof Identity>(k: K, patch: Partial<Identity[K]>) => setDraft((d) => (d ? { ...d, [k]: { ...(d[k] as object), ...patch } } : d))

  /** ذخیره: هویت را (نسخهٔ تازه) می‌نویسد. */
  const save = () =>
    act.run(async () => {
      const r = await api.put<IdentityPayload & { new_version: boolean }>(`/pages/${page.id}/identity`, { data: draft, note })
      q.setData(r)
      setNote('')
    }, { success: t('ci.saved') })
  /** جادوگر: پیشنهادی از دادهٔ موجودِ کانال. */
  const wizard = () => act.run(async () => setProposal(await api.post<Proposal>(`/pages/${page.id}/identity/wizard`, {})))
  /** پیشنهادِ جادوگر را به پیش‌نویس می‌آورد (ذخیره نمی‌شود تا خودتان بخواهید). */
  const adopt = () => {
    if (proposal) setDraft((d) => (d ? (mergeEmpty(d, proposal.data, !q.data?.exists || !!q.data?.blank) as Identity) : proposal.data))
    setProposal(null)
  }

  return (
    <Async q={q} skeleton={<CardSkeletons n={3} />}>
      {(d) => {
        if (!draft) return null
        const o = d.options
        /** فهرستِ گزینه‌های سرور را به گزینه‌های فهرستِ کشویی تبدیل می‌کند. */
        const opts = (xs: Opt[]) => xs.map((x) => ({ value: x.key, label: lab(x, lang) }))
        const pillarTotal = Math.round(draft.pillars.reduce((n, p) => n + (p.share || 0), 0) * 10) / 10
        return (
          <div className="stack" data-testid="identity-tab">
            <Card title={t('ci.title')} actions={<Badge tone={d.exists ? 'primary' : 'neutral'}>{d.exists ? t('ci.version', { n: f.num(d.version) }) : t('ci.none')}</Badge>}>
              <div className="stack">
                <p className="muted">{t('ci.intro')}</p>
                {!d.exists && <Notice tone="info">{t('ci.empty_note')}</Notice>}
                <div className="row">
                  <Button icon="spark" busy={act.busy} onClick={wizard} data-testid="identity-wizard">{t('ci.wizard')}</Button>
                  <Button variant="primary" icon="save" busy={act.busy} disabled={!dirty} onClick={save} data-testid="identity-save">{t('ci.save')}</Button>
                  <TextField className="grow" label={t('ci.note')} value={note} onChange={setNote} maxLength={300} placeholder={t('ci.note_ph')} />
                </div>
              </div>
            </Card>

            {proposal && (
              <Card title={t('ci.proposal')} actions={<Button size="sm" variant="ghost" onClick={() => setProposal(null)}>{t('common.close')}</Button>}>
                <div className="stack" data-testid="identity-proposal">
                  <p className="small muted">{t('ci.proposal_note', { e: f.num(proposal.stats.episodes ?? 0) })}</p>
                  <ul className="stack-sm">
                    {Object.entries(proposal.evidence).map(([k, v]) => (
                      <li key={k} className="small"><b>{tr('ci.sec_' + k, k)}:</b> {v}</li>
                    ))}
                  </ul>
                  {proposal.gaps.length > 0 && (
                    <Notice tone="warn">
                      <strong>{t('ci.gaps')}</strong>
                      <ul>{proposal.gaps.map((g) => <li key={g.field}>{g.message_fa}</li>)}</ul>
                    </Notice>
                  )}
                  <div className="row">
                    <Button variant="primary" icon="check" onClick={adopt}>{t('ci.adopt')}</Button>
                    <span className="small muted">{t('ci.adopt_hint')}</span>
                  </div>
                </div>
              </Card>
            )}

            <Fold title={t('ci.sec_goal')} open>
              <SelectField label={t('ci.goal_type')} value={draft.goal.type} onChange={(v) => up('goal', { type: v })} options={opts(o.goal_types)} />
              <AreaField label={t('ci.goal_statement')} compact value={draft.goal.statement} onChange={(v) => up('goal', { statement: v })} hint={t('ci.goal_hint')} />
              <TextField label={t('ci.goal_success')} value={draft.goal.success} onChange={(v) => up('goal', { success: v })} />
            </Fold>

            <Fold title={t('ci.sec_niche')} open>
              <AreaField label={t('ci.niche_statement')} compact value={draft.niche.statement} onChange={(v) => up('niche', { statement: v })} />
              <TagsField label={t('ci.topics_in')} hint={t('ci.topics_in_hint')} value={draft.niche.topics_in} onChange={(v) => up('niche', { topics_in: v })} />
              <TagsField label={t('ci.topics_out')} hint={t('ci.topics_out_hint')} value={draft.niche.topics_out} onChange={(v) => up('niche', { topics_out: v })} />
              <TagsField label={t('ci.keywords')} hint={t('ci.keywords_hint')} value={draft.niche.keywords} onChange={(v) => up('niche', { keywords: v })} />
            </Fold>

            <Fold title={t('ci.sec_audience')}>
              <div className="grid-2">
                <TextField label={t('ci.aud_who')} value={draft.audience.who} onChange={(v) => up('audience', { who: v })} />
                <TextField label={t('ci.aud_age')} value={draft.audience.age} onChange={(v) => up('audience', { age: v })} />
                <TextField label={t('ci.aud_level')} value={draft.audience.level} onChange={(v) => up('audience', { level: v })} />
                <TextField label={t('ci.aud_needs')} value={draft.audience.needs} onChange={(v) => up('audience', { needs: v })} />
              </div>
            </Fold>

            <Fold title={t('ci.sec_pillars')} badge={<Badge tone={Math.abs(pillarTotal - 100) < 0.2 || draft.pillars.length === 0 ? 'ok' : 'warn'}>{f.num(pillarTotal)}٪</Badge>} open>
              <p className="small muted">{t('ci.pillars_hint')}</p>
              {draft.pillars.map((p, i) => (
                <div key={p.key ?? `n${i}`} className="stack-sm card flat">
                  <div className="ci-share-row">
                    <TextField label={t('ci.pillar_title')} value={p.title} onChange={(v) => setDraft({ ...draft, pillars: draft.pillars.map((x, j) => (j === i ? { ...x, title: v } : x)) })} />
                    <NumberField label={t('ci.pillar_share')} min={0} max={100} step={5} value={p.share} onChange={(v) => setDraft({ ...draft, pillars: draft.pillars.map((x, j) => (j === i ? { ...x, share: v ?? 0 } : x)) })} />
                    <Button variant="ghost" iconOnly icon="trash" aria-label={t('common.remove')} onClick={() => setDraft({ ...draft, pillars: draft.pillars.filter((_, j) => j !== i) })} />
                  </div>
                  <TagsField label={t('ci.pillar_keywords')} value={p.keywords} onChange={(v) => setDraft({ ...draft, pillars: draft.pillars.map((x, j) => (j === i ? { ...x, keywords: v } : x)) })} />
                </div>
              ))}
              <div className="row">
                <Button size="sm" icon="plus" disabled={draft.pillars.length >= 8} onClick={() => setDraft({ ...draft, pillars: [...draft.pillars, { title: '', share: 0, keywords: [] }] })}>{t('ci.pillar_add')}</Button>
                <Button size="sm" disabled={draft.pillars.length === 0} onClick={() => setDraft({ ...draft, pillars: draft.pillars.map((p) => ({ ...p, share: Math.round(1000 / draft.pillars.length) / 10 })) })}>{t('ci.pillar_equal')}</Button>
                <span className="small muted">{t('ci.pillar_norm')}</span>
              </div>
            </Fold>

            <Fold title={t('ci.sec_visual')}>
              <p className="small muted">{d.style_name ? t('ci.style_now', { s: d.style_name }) : t('ci.style_none')}</p>
              <StylePicker value={{ style_key: draft.visual.style_key, realism: draft.visual.realism, theme_key: '' }} onChange={(l) => up('visual', { style_key: l.style_key, realism: l.realism })} showTheme={false} name="ci-look" scroll />
              <div className="grid-2">
                <SelectField label={t('ci.aspect')} value={draft.visual.aspect_ratio} onChange={(v) => up('visual', { aspect_ratio: v })} options={['9:16', '1:1', '16:9'].map((x) => ({ value: x, label: t('aspect.' + x.replace(':', '_')) }))} />
              </div>
              <TagsField label={t('ci.palette')} hint={t('ci.palette_hint')} ltr value={draft.visual.palette} onChange={(v) => up('visual', { palette: v })} />
              <TagsField label={t('ci.motifs')} value={draft.visual.motifs} onChange={(v) => up('visual', { motifs: v })} />
              <TagsField label={t('ci.avoid')} value={draft.visual.avoid} onChange={(v) => up('visual', { avoid: v })} />
            </Fold>

            <Fold title={t('ci.sec_animation')}>
              <div className="grid-2">
                <SelectField label={t('ci.pace')} value={draft.animation.pace} onChange={(v) => up('animation', { pace: v })} options={opts(o.paces)} />
                <NumberField label={t('ci.hook_sec')} min={1} max={10} value={draft.animation.hook_sec} onChange={(v) => up('animation', { hook_sec: v ?? 3 })} />
              </div>
              <TagsField label={t('ci.techniques')} ltr value={draft.animation.techniques} onChange={(v) => up('animation', { techniques: v })} />
              <AreaField label={t('ci.anim_notes')} compact value={draft.animation.notes} onChange={(v) => up('animation', { notes: v })} />
            </Fold>

            <Fold title={t('ci.sec_characters')}>
              <div className="grid-2">
                <SelectField label={t('ci.char_rule')} value={draft.characters.rule} onChange={(v) => up('characters', { rule: v })} options={opts(o.char_rules)} />
                <TextField label={t('ci.narrator')} value={draft.characters.narrator} onChange={(v) => up('characters', { narrator: v })} hint={t('ci.narrator_hint')} />
              </div>
              {d.characters.length > 0 && (
                <div className="tone-chips" role="group" aria-label={t('ci.cast')}>
                  {d.characters.map((c) => {
                    const on = draft.characters.cast.includes(c.name)
                    return (
                      <button key={c.id} type="button" className={'tone-chip' + (on ? ' active' : '')} aria-pressed={on} onClick={() => up('characters', { cast: on ? draft.characters.cast.filter((x) => x !== c.name) : [...draft.characters.cast, c.name] })}>
                        {c.name}
                      </button>
                    )
                  })}
                </div>
              )}
              <TagsField label={t('ci.cast')} hint={t('ci.cast_hint')} value={draft.characters.cast} onChange={(v) => up('characters', { cast: v })} />
            </Fold>

            <Fold title={t('ci.sec_voice')}>
              <p className="small muted">{t('ci.voice_hint')}</p>
              <TonePicker
                value={{ emotion: draft.voice.emotion, intensity: draft.voice.intensity, speed: draft.voice.speed }}
                onChange={(v) => up('voice', { emotion: v.emotion ?? draft.voice.emotion, intensity: v.intensity ?? draft.voice.intensity, speed: v.speed ?? draft.voice.speed })}
                pageId={page.id}
                compact
              />
              {tones.data && (
                <div className="stack-sm">
                  <div className="field-label">{t('ci.voice_allowed')}</div>
                  <div className="tone-chips" role="group" aria-label={t('ci.voice_allowed')}>
                    {tones.data.emotions.map((e) => {
                      const on = draft.voice.allowed.includes(e.key)
                      return (
                        <button key={e.key} type="button" className={'tone-chip' + (on ? ' active' : '')} aria-pressed={on} onClick={() => up('voice', { allowed: on ? draft.voice.allowed.filter((x) => x !== e.key) : [...draft.voice.allowed, e.key] })}>
                          {lang === 'en' ? e.en : e.fa}
                        </button>
                      )
                    })}
                  </div>
                  <p className="small muted">{t('ci.voice_allowed_hint')}</p>
                </div>
              )}
              <SwitchField label={t('ci.voice_script')} hint={t('ci.voice_script_hint')} checked={draft.voice.follow_script} onChange={(v) => up('voice', { follow_script: v })} />
              <SwitchField label={t('ci.voice_sync')} hint={t('ci.voice_sync_hint')} checked={draft.voice.sync} onChange={(v) => up('voice', { sync: v })} />
            </Fold>

            <Fold title={t('ci.sec_rhythm')}>
              <div className="grid-2">
                <NumberField label={t('ci.per_week')} min={1} max={21} value={draft.rhythm.per_week} onChange={(v) => up('rhythm', { per_week: v ?? 3 })} />
                <TextField label={t('ci.time')} ltr placeholder="20:00" value={draft.rhythm.time} onChange={(v) => up('rhythm', { time: v })} />
                <NumberField label={t('ci.len_min')} min={5} max={600} value={draft.rhythm.length_min} onChange={(v) => up('rhythm', { length_min: v ?? 15 })} />
                <NumberField label={t('ci.len_max')} min={5} max={600} value={draft.rhythm.length_max} onChange={(v) => up('rhythm', { length_max: v ?? 60 })} />
              </div>
              <div className="tone-chips" role="group" aria-label={t('ci.days')}>
                {o.weekdays.map((w) => {
                  const on = draft.rhythm.days.includes(w)
                  return (
                    <button key={w} type="button" className={'tone-chip' + (on ? ' active' : '')} aria-pressed={on} onClick={() => up('rhythm', { days: on ? draft.rhythm.days.filter((x) => x !== w) : [...draft.rhythm.days, w] })}>
                      {tr('day.' + w, w)}
                    </button>
                  )
                })}
              </div>
            </Fold>

            <Fold title={t('ci.sec_publish')}>
              <div className="grid-2">
                <SelectField label={t('ci.lang_primary')} value={draft.language.primary} onChange={(v) => up('language', { primary: v, languages: Array.from(new Set([v, ...draft.language.languages])) })} options={[{ value: 'fa', label: 'فارسی' }, { value: 'en', label: 'English' }]} />
                <NumberField label={t('ci.tag_max')} min={0} max={30} value={draft.hashtags.max} onChange={(v) => up('hashtags', { max: v ?? 8 })} />
              </div>
              <TagsField label={t('ci.tag_required')} value={draft.hashtags.required} onChange={(v) => up('hashtags', { required: v })} />
              <TagsField label={t('ci.tag_banned')} value={draft.hashtags.banned} onChange={(v) => up('hashtags', { banned: v })} />
              <SwitchField label={t('ci.cta_required')} checked={draft.cta.required} onChange={(v) => up('cta', { required: v })} />
              <TextField label={t('ci.cta_text')} value={draft.cta.text} onChange={(v) => up('cta', { text: v })} disabled={!draft.cta.required} />
            </Fold>

            <Fold title={t('ci.sec_never')} badge={<Badge tone={draft.never.length ? 'warn' : 'neutral'}>{f.num(draft.never.length)}</Badge>} open>
              <p className="small muted">{t('ci.never_hint')}</p>
              {draft.never.map((r, i) => (
                <div key={r.id ?? `n${i}`} className="stack-sm card flat">
                  <div className="grid-2">
                    <SelectField label={t('ci.never_kind')} value={r.kind} onChange={(v) => setDraft({ ...draft, never: draft.never.map((x, j) => (j === i ? { ...x, kind: v } : x)) })} options={opts(o.never_kinds)} />
                    <TextField label={t('ci.never_text')} value={r.text} onChange={(v) => setDraft({ ...draft, never: draft.never.map((x, j) => (j === i ? { ...x, text: v } : x)) })} />
                  </div>
                  <TagsField label={t('ci.never_words')} hint={t('ci.never_words_hint')} value={r.words} onChange={(v) => setDraft({ ...draft, never: draft.never.map((x, j) => (j === i ? { ...x, words: v } : x)) })} />
                  <NeverStatus rule={r} saved={d.data.never.find((x) => !!x.id && x.id === r.id)} />
                  <div><Button size="sm" variant="ghost" icon="trash" onClick={() => setDraft({ ...draft, never: draft.never.filter((_, j) => j !== i) })}>{t('common.remove')}</Button></div>
                </div>
              ))}
              <div><Button size="sm" icon="plus" onClick={() => setDraft({ ...draft, never: [...draft.never, { kind: 'word', text: '', words: [] }] })}>{t('ci.never_add')}</Button></div>
            </Fold>

            <Fold title={t('ci.sec_guard')}>
              <SelectField label={t('ci.strictness')} value={draft.guard.strictness} onChange={(v) => up('guard', { strictness: v })} options={opts(o.strictness)} hint={t('ci.strictness_hint')} />
            </Fold>

            <ConsistencyCard pageId={page.id} reloadKey={d.version} />
            <AlgorithmCard pageId={page.id} />
            <VersionsCard pageId={page.id} reloadKey={d.version} onRestored={q.reload} confirmFn={confirm} />
          </div>
        )
      }}
    </Async>
  )
}

/** کارتِ نمرهٔ ثباتِ پست‌های اخیر. */
function ConsistencyCard({ pageId, reloadKey }: { pageId: number; reloadKey: number }) {
  const { t, f } = useI18n()
  const act = useAction()
  const q = useQuery<Consistency>(`/pages/${pageId}/identity/consistency?k=${reloadKey}`)
  /** نمره را برای روند ذخیره می‌کند. */
  const record = () => act.run(async () => { await api.post(`/pages/${pageId}/identity/consistency`, {}); q.reload() }, { success: t('ci.cons_recorded') })
  return (
    <Fold title={t('ci.sec_consistency')} open badge={q.data?.score != null ? <Badge tone={q.data.score >= 70 ? 'ok' : 'warn'}>{f.num(q.data.score)}</Badge> : undefined} testid="identity-consistency">
      <Async q={q} skeleton={<CardSkeletons n={1} />}>
        {(c) =>
          !c.enabled ? (
            <Notice tone="info">{c.summary_fa}</Notice>
          ) : (
            <div className="stack">
              <div className="ci-score">
                {c.score != null && <span className="num">{f.num(c.score)}</span>}
                <span className="strong">{c.band_fa}</span>
                {c.delta != null && c.delta !== 0 && <Badge tone={c.delta > 0 ? 'ok' : 'warn'}>{c.delta > 0 ? '+' : ''}{f.num(c.delta)}</Badge>}
              </div>
              <p className="small muted">{c.summary_fa} {t('ci.cons_scope')}</p>
              {c.dims.map((x) => (
                <div key={x.key} className="stack-sm">
                  <div className="ci-dim">
                    <span className="strong">{x.label_fa}</span>
                    <div className="ci-bar" aria-hidden="true"><span className={x.score != null ? barTone(x.score) : ''} style={{ width: `${x.score ?? 0}%` }} /></div>
                    <span className="ltr small">{x.score != null ? f.num(x.score) : '—'}</span>
                  </div>
                  <p className="small muted">{x.reason_fa}{x.tip_fa ? ` — ${x.tip_fa}` : ''}</p>
                </div>
              ))}
              <div className="row">
                <Button size="sm" icon="save" busy={act.busy} onClick={record} disabled={c.score == null}>{t('ci.cons_record')}</Button>
                {c.history.length > 1 && <span className="small muted">{t('ci.cons_history')}: {c.history.slice(0, 8).map((h) => f.num(h.score)).join(' ، ')}</span>}
              </div>
            </div>
          )
        }
      </Async>
    </Fold>
  )
}

/** وضعیتِ یک مورد در فهرستِ الگوریتم. */
const STATUS_TONE: Record<string, 'ok' | 'warn' | 'info' | 'neutral'> = { ok: 'ok', warn: 'warn', todo: 'info', na: 'neutral' }

/** کارتِ فهرستِ صادقانهٔ الگوریتم. */
function AlgorithmCard({ pageId }: { pageId: number }) {
  const { t, tr, lang } = useI18n()
  const q = useQuery<Algo>(`/pages/${pageId}/identity/algorithm`)
  return (
    <Fold title={t('ci.sec_algo')} testid="identity-algo">
      <Async q={q} skeleton={<CardSkeletons n={1} />}>
        {(a) => (
          <div className="stack">
            <Notice tone="warn">{lang === 'en' ? a.disclaimer_en : a.disclaimer_fa}</Notice>
            <ul className="stack">
              {a.items.map((it) => (
                <li key={it.key} className="stack-sm card flat" data-testid={`algo-${it.key}`}>
                  <div className="row between">
                    <span className="strong">{it.title_fa}</span>
                    <span className="row">
                      <Badge tone={STATUS_TONE[it.status] ?? 'neutral'}>{tr('ci.algo_' + it.status, it.status)}</Badge>
                      <Badge>{it.basis_fa}</Badge>
                    </span>
                  </div>
                  <p className="small">{it.why_fa}</p>
                  <p className="small muted">{it.detail_fa}</p>
                  {it.status !== 'ok' && <p className="small"><b>{t('ci.algo_how')}:</b> {it.how_fa}</p>}
                </li>
              ))}
            </ul>
          </div>
        )}
      </Async>
    </Fold>
  )
}

/** کارتِ نسخه‌ها و بازگرداندن. */
function VersionsCard({ pageId, reloadKey, onRestored, confirmFn }: { pageId: number; reloadKey: number; onRestored: () => void; confirmFn: ReturnType<typeof useConfirm> }) {
  const { t, tr, f } = useI18n()
  const act = useAction()
  const q = useQuery<{ versions: VersionRow[] }>(`/pages/${pageId}/identity/versions?k=${reloadKey}`)
  /** نسخهٔ قدیمی را به‌عنوانِ نسخهٔ تازه برمی‌گرداند. */
  const restore = async (v: VersionRow) => {
    if (!(await confirmFn({ message: t('ci.restore_confirm', { n: f.num(v.version) }), confirmLabel: t('ci.restore') }))) return
    await act.run(async () => { await api.post(`/pages/${pageId}/identity/restore`, { version: v.version }); onRestored() }, { success: t('ci.restored') })
  }
  return (
    <Fold title={t('ci.sec_versions')} testid="identity-versions">
      <Async q={q} skeleton={<CardSkeletons n={1} />}>
        {(d) =>
          d.versions.length === 0 ? (
            <p className="muted">{t('ci.no_versions')}</p>
          ) : (
            <ul className="stack-sm">
              {d.versions.map((v) => (
                <li key={v.version} className="row between">
                  <span>
                    <b>{t('ci.version', { n: f.num(v.version) })}</b> <span className="small muted">{f.dateTime(v.created_at)} · {tr('ci.actor_' + v.actor, v.actor)}</span>
                    {v.note && <span className="small"> — {v.note}</span>}
                  </span>
                  {v.current ? <Badge tone="ok">{t('ci.current')}</Badge> : <Button size="sm" busy={act.busy} onClick={() => restore(v)}>{t('ci.restore')}</Button>}
                </li>
              ))}
            </ul>
          )
        }
      </Async>
    </Fold>
  )
}
