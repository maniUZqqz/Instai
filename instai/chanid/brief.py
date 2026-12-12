"""متنِ «هویتِ کانال» برای تولیدکننده‌ها: یک بندِ کوتاهِ انگلیسی (با مقدارهای فارسی) که به پرامپتِ سیستمیِ هر نقشِ مدل زبانی اضافه می‌شود تا ایده، فیلم‌نامه، کپشن و طراحی در چارچوبِ هویت بمانند. `for_page` متن را می‌سازد، `attach` آن را در `meta["identity_brief"]` می‌گذارد و `agents/runner.call_json` همان کلید را به پرامپت می‌افزاید؛ هویتِ خالی ⇐ هیچ.

The text of the channel identity for the generators: a short English clause (with Persian values) added to the system prompt of every language-model role, so ideas, scripts, captions
and designs stay inside the identity. `for_page` builds it, `attach` puts it into `meta["identity_brief"]`, and `agents/runner.call_json` appends that key to the prompt. An empty identity gives nothing.
"""
from __future__ import annotations

from . import schema, service

MARK = "CHANNEL IDENTITY"


def _j(items: list, n: int = 8) -> str:
    """فهرست را با ویرگول می‌چسباند (حداکثر n مورد)."""
    return ", ".join(str(x) for x in items[:n] if x)


def render(d: dict, *, behind: str = "") -> str:
    """از دادهٔ نرمال‌شدهٔ هویت متنِ پرامپت می‌سازد (خالی ⇐ رشتهٔ تهی). `behind`: ستونی که الان از سهمش عقب است.

    Build the prompt text from a normalised identity (empty ⇒ ''). `behind` names the pillar that is most behind its share."""
    if not d or schema.is_blank(d):
        return ""
    lines = [f"{MARK} (fixed. Every idea, script, caption, title and picture MUST stay inside it. If a request conflicts with it, follow the identity.):"]
    g = d["goal"]
    if g["statement"]:
        lines.append(f"- Goal ({g['type']}): {g['statement']}" + (f" Success means: {g['success']}." if g["success"] else ""))
    n = d["niche"]
    if n["statement"]:
        lines.append(f"- Niche: {n['statement']}")
    if n["topics_in"]:
        lines.append(f"- Stay inside these topics: {_j(n['topics_in'], 12)}")
    if n["topics_out"]:
        lines.append(f"- Never make content about: {_j(n['topics_out'], 12)}")
    a = d["audience"]
    aud = "; ".join(x for x in (a["who"], a["age"], a["level"], a["needs"]) if x)
    if aud:
        lines.append(f"- Audience: {aud}")
    if d["pillars"]:
        lines.append("- Content pillars (target share of posts): " + "; ".join(
            f"{p['title']} {p['share']:g}%" + (f" ({_j(p['keywords'], 4)})" if p["keywords"] else "") for p in d["pillars"]))
        if behind:
            lines.append(f"- This item should serve the pillar that is most behind its share right now: {behind}")
    v = d["visual"]
    vis = [x for x in (v["style_key"] and f"style {v['style_key']}", v["realism"], v["palette"] and "palette " + _j(v["palette"], 6),
                       v["motifs"] and "motifs " + _j(v["motifs"], 6), v["avoid"] and "avoid " + _j(v["avoid"], 6)) if x]
    if vis:
        lines.append("- Visual identity: " + "; ".join(str(x) for x in vis) + f"; aspect {v['aspect_ratio']}")
    an = d["animation"]
    lines.append(f"- Animation: {an['pace']} pace, the hook inside the first {an['hook_sec']} seconds" + (f"; {an['notes']}" if an["notes"] else ""))
    c = d["characters"]
    if c["cast"]:
        rule = {"only_cast": "use ONLY these characters", "mostly": "mostly these characters", "free": "these are the regulars"}[c["rule"]]
        lines.append(f"- Characters ({rule}): {_j(c['cast'], 10)}" + (f"; narrator: {c['narrator']}" if c["narrator"] else ""))
    vo = d["voice"]
    lines.append(f"- Voice tone: default {vo['emotion']}" + (f"; allowed {_j(vo['allowed'], 8)}" if vo["allowed"] else ""))
    r = d["rhythm"]
    lines.append(f"- Rhythm: {r['per_week']} posts a week, {r['length_min']}-{r['length_max']} seconds each")
    lines.append(f"- Language: {d['language']['primary']}")
    if d["cta"]["required"] and d["cta"]["text"]:
        lines.append(f"- Every post ends with this call to action: {d['cta']['text']}")
    h = d["hashtags"]
    lines.append(f"- Hashtags: at most {h['max']}" + (f"; always {_j(h['required'], 6)}" if h["required"] else "") + (f"; never {_j(h['banned'], 6)}" if h["banned"] else ""))
    if d["never"]:
        lines.append("- Never do: " + "; ".join(f"[{x['kind']}] {x['text']}" for x in d["never"][:12]))
    return "\n".join(lines)


def for_page(page) -> str:
    """متنِ هویتِ یک صفحه برای پرامپت‌ها (خالی اگر هویتی نیست)."""
    d = service.data_of(page)
    if not d:
        return ""
    behind = ""
    if d["pillars"]:
        try:
            from . import analysis

            behind = analysis.pillar_behind(page, d)
        except Exception:  # noqa: BLE001 - the brief never blocks a generator
            behind = ""
    return render(d, behind=behind)


def attach(meta: dict, page) -> dict:
    """`meta["identity_brief"]` را می‌گذارد (اگر هویتی هست) و خودِ `meta` را برمی‌گرداند؛ هرگز خطا نمی‌دهد.

    Put `meta["identity_brief"]` (when the page has an identity) and return `meta`; never raises."""
    try:
        text = for_page(page)
    except Exception:  # noqa: BLE001
        text = ""
    if text:
        meta["identity_brief"] = text
    return meta
