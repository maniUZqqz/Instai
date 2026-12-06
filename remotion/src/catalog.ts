// The list of compositions: used by the render (Root.tsx registers every entry with Remotion) and by the InstAI page (the picker, the form
// and the live preview). One file, so the preview and the rendered video can never disagree.
import React from 'react'
import { Explainer, explainerDuration, type ExplainerProps } from './compositions/Explainer'
import { KineticText, kineticDuration, type KineticTextProps } from './compositions/KineticText'
import { LowerThird, lowerThirdDuration, type LowerThirdProps } from './compositions/LowerThird'
import { TitleCard, titleCardDuration, type TitleCardProps } from './compositions/TitleCard'
import { DEFAULT_KIT, normalizeKit, type StyleKit } from './kit/theme'
import { ScenePlan, planMeta } from './components/ScenePlan'
import { COMPONENT_DEFS, sceneOf, templatePlan, type ComponentDef, type DefField } from './components/defs'
import { hasArabic } from './components/util'

export const FPS = 30

export const SIZES = {
  landscape: { w: 1920, h: 1080, fa: 'افقی ۱۶:۹ (یوتیوب، وب)', en: 'Landscape 16:9 (YouTube, web)' },
  vertical: { w: 1080, h: 1920, fa: 'عمودی ۹:۱۶ (ریلز، شورت، استوری)', en: 'Vertical 9:16 (Reels, Shorts, Stories)' },
  square: { w: 1080, h: 1080, fa: 'مربع ۱:۱ (پست)', en: 'Square 1:1 (post)' },
} as const
export type SizeId = keyof typeof SIZES

export type Lang = 'fa' | 'en'

export type Field = Omit<DefField, 'type'> & {
  /** text | textarea | lines (one string per line) | steps (title | body) | rows (objects, one per line: a | b | c) | number | select | checkbox | json (the whole scene plan) */
  type: DefField['type'] | 'steps' | 'json'
}

/** The props every composition gets from the page / the render job: the style kit, the output size, and its own content. */
export type CommonProps = { kit: StyleKit; size: SizeId; fontBase?: string }

export type CompositionDef = {
  id: string
  /** titles | kinetic | explainers: the first four; plan: the scene plan; scene | data | text: the component library (ScenePlan with one scene) */
  group: 'titles' | 'kinetic' | 'explainers' | 'plan' | 'scene' | 'data' | 'text'
  /** the plan component behind a library entry (its labels, fields and samples) */
  component_def?: ComponentDef
  fa: string
  en: string
  descFa: string
  descEn: string
  /** the file that holds its code (shown on the page) */
  file: string
  component: React.FC<any>
  defaults: (lang: Lang) => Record<string, unknown>
  duration: (props: any, fps: number) => number
  fields: Field[]
}

const ANIMS = [
  { value: 'auto', fa: 'مطابق سبک (پیشنهادی)', en: 'As the style says (recommended)' },
  { value: 'none', fa: 'بدون حرکت', en: 'None' },
  { value: 'fade', fa: 'محو شدن', en: 'Fade' },
  { value: 'pop', fa: 'پاپ (بزرگ شدن)', en: 'Pop' },
  { value: 'slide', fa: 'لغزیدن', en: 'Slide' },
  { value: 'typewriter', fa: 'ماشین‌تحریر', en: 'Typewriter' },
]

const BASE_COMPOSITIONS: CompositionDef[] = [
  {
    id: 'TitleCard',
    group: 'titles',
    fa: 'تیتر',
    en: 'Title card',
    descFa: 'یک تیتر بزرگ با زیرعنوان و خط تأکید؛ ورود تیتر (پاپ، لغزش، ماشین‌تحریر ...) از سبک و تم انتخاب‌شده می‌آید.',
    descEn: 'A big title with a subtitle and an accent bar; the way it enters (pop, slide, typewriter ...) comes from the chosen style and theme.',
    file: 'compositions/TitleCard.tsx',
    component: TitleCard,
    // مقدارهای نمونهٔ پیش‌فرضِ این ترکیب به زبانِ داده‌شده (فارسی یا انگلیسی).
    defaults: (lang) =>
      lang === 'fa'
        ? { title: 'عنوان ویدیوی شما', subtitle: 'یک زیرعنوان کوتاه و روشن', kicker: 'قسمت ۱', animation: 'auto' }
        : { title: 'Your video title', subtitle: 'A short, clear subtitle', kicker: 'Episode 1', animation: 'auto' },
    // طولِ این ترکیب بر حسبِ فریم از روی ورودی‌ها و نرخِ فریم.
    duration: (p: TitleCardProps, fps) => titleCardDuration(p, fps),
    fields: [
      { key: 'kicker', type: 'text', fa: 'سرتیتر کوچک', en: 'Kicker' },
      { key: 'title', type: 'text', fa: 'عنوان', en: 'Title' },
      { key: 'subtitle', type: 'text', fa: 'زیرعنوان', en: 'Subtitle' },
      { key: 'animation', type: 'select', fa: 'حرکت تیتر', en: 'Title motion', options: ANIMS },
    ],
  },
  {
    id: 'KineticText',
    group: 'kinetic',
    fa: 'متن متحرک',
    en: 'Kinetic text',
    descFa: 'متن کلمه‌به‌کلمه روی صفحه می‌آید؛ ضرب‌آهنگ و نوع ورود هر کلمه از سبک می‌آید. کلمهٔ مهم را بین ستاره بگذارید: *مهم*.',
    descEn: 'The script appears word by word; the beat and the way each word enters come from the style. Put an important word between stars: *important*.',
    file: 'compositions/KineticText.tsx',
    component: KineticText,
    // مقدارهای نمونهٔ پیش‌فرضِ این ترکیب به زبانِ داده‌شده (فارسی یا انگلیسی).
    defaults: (lang) =>
      lang === 'fa'
        ? { lines: ['*یک* ایده، *یک* ویدیو', 'هر کلمه با ضرب‌آهنگ سبک انتخاب‌شده می‌آید', 'متن را عوض کنید و *پیش‌نمایش* را ببینید'] }
        : { lines: ['*One* idea, *one* video', 'every word enters with the beat of the chosen style', 'change the text and watch the *preview*'] },
    // طولِ این ترکیب بر حسبِ فریم از روی ورودی‌ها و نرخِ فریم.
    duration: (p: KineticTextProps, fps) => kineticDuration(p, fps),
    fields: [{ key: 'lines', type: 'lines', fa: 'متن (هر خط = یک صحنه؛ کلمهٔ مهم: *کلمه*)', en: 'Text (one line per screen; important word: *word*)' }],
  },
  {
    id: 'Explainer',
    group: 'explainers',
    fa: 'توضیحی (مرحله‌به‌مرحله)',
    en: 'Explainer (step by step)',
    descFa: 'یک موضوع، سپس یک کارت برای هر مرحله با شماره، عنوان و یک جمله، نوار پیشرفت و جملهٔ پایانی.',
    descEn: 'A topic, then one card per step with a number, a title and a sentence, a progress bar and a closing line.',
    file: 'compositions/Explainer.tsx',
    component: Explainer,
    // مقدارهای نمونهٔ پیش‌فرضِ این ترکیب به زبانِ داده‌شده (فارسی یا انگلیسی).
    defaults: (lang) =>
      lang === 'fa'
        ? { title: 'چطور کار می‌کند؟', steps: [{ title: 'یک سبک انتخاب کنید', body: 'سبک رنگ، حرکت و حس ویدیو را تعیین می‌کند.' }, { title: 'متن را بنویسید', body: 'عنوان، مرحله‌ها و جملهٔ پایانی را وارد کنید.' }, { title: 'پیش‌نمایش و ساخت', body: 'اول پیش‌نمایش را ببینید، بعد ویدیو را بسازید.' }], outro: 'همین‌قدر ساده' }
        : { title: 'How does it work?', steps: [{ title: 'Pick a style', body: 'The style sets the colour, the motion and the feel.' }, { title: 'Write the text', body: 'Enter the title, the steps and the closing line.' }, { title: 'Preview and render', body: 'Watch the preview first, then make the video.' }], outro: 'It is that simple' },
    // طولِ این ترکیب بر حسبِ فریم از روی ورودی‌ها و نرخِ فریم.
    duration: (p: ExplainerProps, fps) => explainerDuration(p, fps),
    fields: [
      { key: 'title', type: 'text', fa: 'موضوع', en: 'Topic' },
      { key: 'steps', type: 'steps', fa: 'مرحله‌ها (هر خط: عنوان | توضیح)', en: 'Steps (one per line: title | explanation)' },
      { key: 'outro', type: 'text', fa: 'جملهٔ پایانی', en: 'Closing line' },
    ],
  },
  {
    id: 'LowerThird',
    group: 'titles',
    fa: 'زیرنویس معرفی (نام و سمت)',
    en: 'Lower third (name and role)',
    descFa: 'نوار معرفی گوینده که از کنار می‌لغزد؛ با گزینهٔ «بدون پس‌زمینه» برای قرار گرفتن روی ویدیوی دیگر.',
    descEn: 'A speaker bar that slides in from the side; with "no backdrop" it can be placed over another video.',
    file: 'compositions/LowerThird.tsx',
    component: LowerThird,
    // مقدارهای نمونهٔ پیش‌فرضِ این ترکیب به زبانِ داده‌شده (فارسی یا انگلیسی).
    defaults: (lang) => (lang === 'fa' ? { name: 'نام و نام‌خانوادگی', role: 'سمت یا عنوان', backdrop: true } : { name: 'Full name', role: 'Role or title', backdrop: true }),
    // طولِ این ترکیب بر حسبِ فریم از روی ورودی‌ها و نرخِ فریم.
    duration: (p: LowerThirdProps, fps) => lowerThirdDuration(p, fps),
    fields: [
      { key: 'name', type: 'text', fa: 'نام', en: 'Name' },
      { key: 'role', type: 'text', fa: 'سمت', en: 'Role' },
      { key: 'backdrop', type: 'checkbox', fa: 'پس‌زمینهٔ سبک نمایش داده شود', en: 'Show the style backdrop' },
    ],
  },
]

// ───────────────────────────────────────────── the scene-plan engine: «ScenePlan» (a whole plan) and one composition per component of the library

/**
 * زبانِ متن‌های یک صحنه: اگر هر متنی حرفِ فارسی داشته باشد فارسی، وگرنه انگلیسی.
 * the language of a scene's texts: Persian when any text holds Persian letters
 */
const langOf = (v: unknown): 'fa' | 'en' => (hasArabic(JSON.stringify(v ?? '')) ? 'fa' : 'en')

type SceneProps = CommonProps & Record<string, any>

/**
 * طرحِ یک صحنهٔ کتابخانه: مقدارهای فرم + اندازه و سریال (وقتی صفحه می‌دهد).
 * the plan of ONE scene of the library: the form's values + the size and the series (when the page gives them)
 */
function oneSpec(def: ComponentDef, p: SceneProps): Record<string, any> {
  const { kit: _kit, size, fontBase: _fb, series, lang, ...values } = p
  return { version: 1, size: size ?? 'landscape', lang: lang ?? langOf(values), fps: FPS, series: series ?? {}, scenes: [sceneOf(def, values)] }
}

/** ترکیبِ مربوط به یک صحنهٔ برنامه را از شناسهٔ مؤلفه می‌سازد. */
function sceneComposition(def: ComponentDef): CompositionDef {
  // کامپوننتِ ترکیبِ این صحنه: ورودی‌ها را به پخش‌کنندهٔ طرحِ صحنه (ScenePlayer) می‌دهد.
  const component: React.FC<any> = (p: SceneProps) => React.createElement(ScenePlan, { kit: normalizeKit(p.kit), size: p.size, fontBase: p.fontBase, spec: oneSpec(def, p) as any })
  component.displayName = def.id
  return {
    id: def.id,
    group: def.group,
    fa: def.fa,
    en: def.en,
    descFa: def.descFa,
    descEn: def.descEn,
    file: 'components/ScenePlan.tsx',
    component,
    // مقدارهای نمونهٔ پیش‌فرضِ این صحنه از تعریفِ خودش.
    defaults: (lang) => def.sample(lang),
    // طولِ ترکیب (فریم) از روی طرحِ صحنه، کیت و اندازه.
    duration: (p: SceneProps, fps) => planMeta({ kit: normalizeKit(p.kit), size: p.size, spec: { ...oneSpec(def, p), fps } as any }).durationInFrames,
    fields: def.fields,
    component_def: def,
  }
}

/**
 * طرحِ نمونهٔ صفحه: یک شاتِ توضیحی به زبانِ انتخاب‌شده.
 * a sample plan of the page: an explainer shot in the chosen language
 */
export function samplePlan(lang: Lang): Record<string, any> {
  return templatePlan('explainer', lang)
}

const PLAN_COMPOSITION: CompositionDef = {
  id: 'ScenePlan',
  group: 'plan',
  fa: 'طرح صحنه (چند صحنه)',
  en: 'Scene plan (several scenes)',
  descFa: 'ویدئوی چندصحنه‌ای از روی یک طرح JSON؛ همان طرحی که برای نماهای «موشن‌گرافیک» قسمت‌ها نوشته می‌شود. هر صحنه یکی از قطعه‌های آماده است و رنگ و حرکتش را از سبک می‌گیرد.',
  descEn: 'A multi-scene video from a JSON plan - the very plan that is written for the «motion graphics» shots of episodes. Every scene is one ready-made component and takes its colours and motion from the style.',
  file: 'components/ScenePlan.tsx',
  component: ScenePlan as unknown as React.FC<any>,
  // مقدارهای نمونهٔ پیش‌فرض: یک طرحِ صحنهٔ نمونه به زبانِ داده‌شده.
  defaults: (lang) => ({ spec: samplePlan(lang) }),
  // طولِ ترکیب (فریم) از روی طرحِ صحنه، کیت و اندازه.
  duration: (p: any, fps) => planMeta({ kit: normalizeKit(p.kit), size: p.size, spec: { ...(p.spec ?? {}), fps } }).durationInFrames,
  fields: [{ key: 'spec', type: 'json', fa: 'طرح صحنه (JSON)', en: 'Scene plan (JSON)' }],
}

export const SCENE_COMPOSITIONS: CompositionDef[] = COMPONENT_DEFS.map(sceneComposition)
export const COMPOSITIONS: CompositionDef[] = [...BASE_COMPOSITIONS, PLAN_COMPOSITION, ...SCENE_COMPOSITIONS]

export const COMPOSITION_IDS = COMPOSITIONS.map((c) => c.id)

/** ترکیب را با شناسه برمی‌گرداند. */
export function byId(id: string): CompositionDef | undefined {
  return COMPOSITIONS.find((c) => c.id === id)
}

/**
 * عرض، ارتفاع، نرخِ فریم و طولِ یک ترکیب برای این props (پخش‌کنندهٔ صفحه و رندر هر دو این را می‌پرسند).
 * Width, height, frame rate and length of a composition for these props (the page's player and the render both ask this).
 */
export function metaFor(id: string, props: Partial<CommonProps> & Record<string, unknown>): { width: number; height: number; fps: number; durationInFrames: number } {
  const def = byId(id)
  const size = SIZES[(props.size as SizeId) in SIZES ? (props.size as SizeId) : 'landscape']
  const full = { kit: DEFAULT_KIT, ...props }
  if (id === 'ScenePlan') {
    const m = planMeta({ kit: normalizeKit(full.kit), size: (props.size as SizeId) ?? undefined, spec: (props as any).spec })
    return { width: m.width, height: m.height, fps: m.fps, durationInFrames: Math.max(30, m.durationInFrames) }
  }
  return { width: size.w, height: size.h, fps: FPS, durationInFrames: Math.max(30, def ? def.duration(full, FPS) : 150) }
}
