/**
 * مشتریِ HTTPِ API: `api.get/post/put/patch/del` با JSON، هدرِ `X-Lang` (زبانِ رابط) و تبدیلِ خطا به `ApiError` (کد، پیام، جزئیات؛ یا `network` وقتی سرور نیست). `errorText` متنِ مناسبِ خطا را می‌دهد.
 */
import { currentLang, translate } from '../i18n'

/**
 * خطای برگشتی از API (`{"error": {"code", "message", "details"}}`) یا خطای شبکه (`code: 'network'`).
 * Error from the API (`{"error": {"code", "message", "details"}}`) or from the network (`code: 'network'`).
 */
/** آیا این «سایتِ وصل‌شده» است؛ `useConnected` پرش می‌کند تا پیامِ خطای ارتباط حرفِ درست بزند. */
export const siteMode = { connected: false }

export class ApiError extends Error {
  code: string
  status: number
  details: unknown
  /** خطا را با کد (مثلاً `gpu_pc_only` یا `network`)، پیام، وضعیتِ HTTP و جزئیاتِ اختیاری می‌سازد؛ `message` همان متنِ آمادهٔ نمایش است. */
  constructor(code: string, message: string, status: number, details?: unknown) {
    super(message)
    this.code = code
    this.status = status
    this.details = details
  }
}

/** یک درخواست را می‌فرستد و JSON را برمی‌گرداند؛ خطای API/شبکه ⇐ ApiError. */
async function request<T>(method: string, path: string, body?: unknown, signal?: AbortSignal): Promise<T> {
  let res: Response
  try {
    res = await fetch('/api' + path, {
      method,
      headers: { 'X-Lang': currentLang(), ...(body !== undefined ? { 'Content-Type': 'application/json' } : {}) },
      body: body !== undefined ? JSON.stringify(body) : undefined,
      signal,
    })
  } catch (e) {
    if ((e as Error)?.name === 'AbortError') throw e
    throw new ApiError('network', translate(siteMode.connected ? 'error.network_site' : 'error.network'), 0)
  }
  if (res.status === 204) return undefined as T
  const text = await res.text()
  let data: unknown = null
  try {
    data = text ? JSON.parse(text) : null
  } catch {
    data = null
  }
  if (!res.ok) {
    const err = (data as { error?: { code?: string; message?: string; details?: unknown } } | null)?.error
    throw new ApiError(err?.code ?? 'error', err?.message ?? translate('error.generic'), res.status, err?.details)
  }
  return data as T
}

export const api = {
  /** درخواستِ GET (با `AbortSignal` اختیاری) و برگرداندنِ JSON. */
  get: <T,>(path: string, signal?: AbortSignal) => request<T>('GET', path, undefined, signal),
  /** درخواستِ POST با بدنهٔ JSON. */
  post: <T,>(path: string, body: unknown = {}) => request<T>('POST', path, body),
  /** درخواستِ PUT با بدنهٔ JSON. */
  put: <T,>(path: string, body: unknown = {}) => request<T>('PUT', path, body),
  /** درخواستِ PATCH با بدنهٔ JSON. */
  patch: <T,>(path: string, body: unknown = {}) => request<T>('PATCH', path, body),
  /** درخواستِ DELETE. */
  del: <T = void,>(path: string) => request<T>('DELETE', path),
}

/** نامِ فیلدهای پرتکرار ⇐ کلیدِ ترجمه. */
const FIELD_NAMES: Record<string, string> = {
  name: 'field.name',
  handle: 'field.handle',
  topic: 'field.topic',
  title: 'field.title',
  text: 'field.text',
  description: 'field.description',
  file: 'field.file',
  image: 'field.image',
  url: 'field.url',
  date: 'field.date',
  time: 'field.time',
  caption: 'field.caption',
  number: 'field.number',
  language: 'field.language',
}

/**
 * نامِ فیلدهای یک خطای اعتبارسنجی، مثلاً «name, handle» (متنِ سرور برای هر فیلد انگلیسی است، پس فقط نامِ فیلدها نشان داده می‌شود).
 * Field names from a validation error, e.g. "name, handle" (the server text for each field is English, so only names are shown).
 */
export function detailFields(err: unknown): string {
  if (!(err instanceof ApiError) || !err.details || typeof err.details !== 'object') return ''
  // نامِ انگلیسیِ فیلد به مشتری نشان داده نمی‌شود؛ فیلدِ ناشناخته کنار گذاشته می‌شود
  const keys = Object.keys(err.details as object).map((k) => FIELD_NAMES[k]).filter(Boolean)
  return keys.map((k) => translate(k)).join('، ')
}

/** پیامِ خطا را به زبانِ رابط برمی‌گرداند. */
export function errorText(e: unknown): string {
  if (e instanceof ApiError) {
    const f = e.code === 'validation_error' ? detailFields(e) : ''
    return f ? `${e.message} (${f})` : e.message
  }
  return translate('error.generic')
}
