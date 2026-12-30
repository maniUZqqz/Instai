"""کدام نما «اکشن» است و در آن چه کسی با چه کسی، کجا و با چه رنگی می‌جنگد؟ فقط از روی واژه‌های انگلیسیِ وصفِ نما؛ بی مدل و بی پایگاهِ داده.

چرا: مدلِ متن گاهی نبرد را «ویدیو» می‌نویسد (مدلِ ویدیو در حرکتِ تند بدن را به هم می‌ریزد) و گاهی قدم زدن را «اکشن». این‌جا هر دو درست می‌شود (``settle``).
فراخوان: ``roles.storyboarder`` و ``production/action_shots.scene_of``."""
from __future__ import annotations

import re

#: کاری که در نمای اکشن می‌گذرد. ورزش کردن اکشن نیست (``moves.guide_for`` پیش از این پرسیده می‌شود)
_BATTLE = r"fight(?:s|ing)?|battl(?:e|es|ing)|duel(?:s|ling)?|combat|showdown|sword\s+fight|attack(?:s|ing|ed)?|energy\s+(?:blast|beam|attack)"
_HITS = (r"punch(?:es|ing)?|kick(?:s|ing)?|strik(?:es|ing)|clash(?:es|ing)?|slash(?:es|ing)?|smash(?:es|ing)?|knock(?:s|ing)?\s+(?:back|down|out)|charg(?:es|ing)\s+(?:at|towards?|into)|"
         r"leap(?:s|ing)?\s+(?:at|towards?)|unleash(?:es|ing)?|lung(?:es?|ing)|(?:final|mighty|powerful|heavy|crushing)\s+blow")
FIGHT, _FULL = re.compile(rf"\b(?:{_BATTLE}|{_HITS})\b", re.I), re.compile(rf"\b(?:{_BATTLE})\b", re.I)
#: «به توپ لگد می‌زند»، «به کیسهٔ بوکس مشت می‌زند»: ورزش است، نه نبرد
_SPORT = re.compile(r"\b(?:balls?|football|soccer|punching\s+bag|heavy\s+bag|sandbag|boxing\s+bag|training|exercis\w+|workout|warm-?up|coach|trainer|fighting\s+(?:cancer|illness|disease|a\s+cold))\b", re.I)
_FOES = (r"demons?|monsters?|beasts?|dragons?|robots?|villains?|enem(?:y|ies)|rivals?|opponents?|creatures?|ghosts?|giants?|warriors?|knights?|ninjas?|samurais?|soldiers?|machines?|aliens?|golems?|"
         r"witch(?:es)?|wizards?|sorcerers?|bandits?|thie(?:f|ves)|vampires?|zomb(?:ie|ies)|skeletons?|trolls?|ogres?|serpents?|fighters?|attackers?|guards?|assassins?")
_JOINS = r"(?!(?:at|to|with|against|on|in|and|of|by|from|towards?|into|over|while|as|is|are|the|an?)\b)"
_FOE = re.compile(rf"\b(?:an?|the|his|her|their|its|one|(two|three|several))\s+((?:{_JOINS}[a-z][\w-]*\s+){{0,5}}?(?:{_FOES}))\b((?:\s+(?:with|made\s+of|in|wearing)\s+[^.;]{{4,140}})?)", re.I)
_HERO = re.compile(r"\b((?:an?|the)\s+(?:[a-z][\w-]*\s+){0,6}?(?:m[ae]n|wom[ae]n|boy|girl|hero|heroine|teenager|student|swords(?:man|woman)|athlete|boxer|person)\b(?:\s+(?:with|in|wearing)\s+[^.;]{4,160})?)", re.I)
_PLACE = re.compile(r"\b(?:in|on|at|inside|above|across|through|over)\s+((?:an?|the)\s+(?:(?!(?:at|in|on|with|and|of)\b)[a-z][\w-]*\s+){0,6}?(?:street|city|town|village|forest|desert|field|rooftop|roof|bridge|temple|arena|ring|gym|stadium|mountains?|valley|beach|"
                    r"shore|sea|sky|castle|palace|hall|alley|square|road|harbou?r|station|tunnel|cave|ruins|courtyard|garden|room|warehouse|factory|school|yard|park|canyon|cliff|river|lake|snow|storm)\b[^.;]{0,90})", re.I)
_STAGE = re.compile(r"\bThe place is ([^.]{4,200})\.")
#: واژه‌های این نقاشی‌ها که سبزند ⇒ زمینهٔ بریدن سرخابی می‌شود
GREEN = re.compile(r"\b(?:green|emerald|olive|jade|teal|turquoise|lime|goblin|orc|leaf|leaves|plant|vines?|moss|frog|lizard|crocodile|snake)\b", re.I)
ANYWHERE = "a wide empty street of a ruined city at night, broken walls on both sides, a pale moon behind storm clouds"

_MAIN = re.compile(r"^\s*Main character: [^.]+\.", re.I)

#: رنگِ نیرو (نامِ انگلیسی، RGB) از واژه‌ها؛ اولی که پیدا شود
_POWER = ((r"fire|flames?|burning|lava|magma|embers?|blaze", "orange"), (r"ice|frost|snow|frozen|water|waves?", "cyan"), (r"lightning|thunder|electric\w*|storm", "blue"), (r"poison\w*|nature|leaves", "green"),
          (r"dark|shadows?|curse\w*|void|violet|purple", "violet"), (r"gold\w*|holy|sun|light", "gold"), (r"blood|crimson|red|rage", "crimson"), (r"wind|air", "white-blue"))
RGB = {"orange": [255, 118, 32], "cyan": [70, 220, 255], "blue": [40, 150, 255], "green": [70, 235, 110], "violet": [150, 80, 255], "gold": [255, 200, 60], "crimson": [240, 40, 60], "white-blue": [175, 225, 255]}
#: رنگِ حریف طوری که از رنگِ قهرمان جدا باشد
_AGAINST = {"orange": "violet", "cyan": "crimson", "blue": "crimson", "green": "violet", "violet": "orange", "gold": "violet", "crimson": "cyan", "white-blue": "crimson"}


def is_fight(text: str) -> bool:
    """آیا این وصف یک نبرد است؟ ضربه‌ای که حریف ندارد (لگد به توپ، مشت به کیسه) نبرد نیست."""
    from . import moves

    text = text or ""
    return bool((_FULL.search(text) or (FIGHT.search(text) and rival(text))) and not _SPORT.search(text)) and moves.guide_for(text) is None


def hero(text: str) -> str:
    """وصفِ قهرمان وقتی فیلم شخصیتِ ثبت‌شده ندارد: نخستین آدمی که نامش آمده، با لباسش. نبود ⇒ خالی."""
    m = _HERO.search(text or "")
    if not m:
        return ""
    act = FIGHT.search(m[1])
    return re.split(r",?\s+(?:who|while|as|and\s+(?:is|he|she))\s", m[1][:act.start()] if act else m[1])[0].strip(" ,")


def rival(text: str) -> str:
    """وصفِ حریف با نشانه‌هایش («a gigantic shadow demon with four glowing eyes»)؛ نبود ⇒ خالی."""
    m = _FOE.search(text or "")
    if not m:
        return ""
    many, noun = m[1], m[2].strip()
    more = re.split(r"\s+(?:in|on|at|inside|above|across)\s+(?:an?|the)\s|\s+(?:while|as|who)\s", m[3])[0]
    return f"{many or ('an' if noun[:1].lower() in 'aeiou' else 'a')} {noun}{more}".strip(" ,")


def place(text: str) -> str:
    """جای نبرد از وصف؛ نبود ⇒ خالی. «The place is …» را ``director`` برای نماهای داستان می‌نویسد."""
    said = _STAGE.search(text or "")
    if said:
        return said[1].strip(" ,")
    m = _PLACE.search(text or "")
    return re.split(r",|\s+(?:while|as|who|with\s+(?:his|her|their|both))\s", m[1])[0].strip(" ,") if m else ""


def colours(text: str) -> tuple[list[int], list[int]]:
    """(رنگِ نیروی قهرمان، رنگِ حریف) به RGB؛ وصف رنگی نگفت ⇒ آبی در برابرِ سرخ. رنگِ خودِ حریف (وصفِ او) به حساب قهرمان نمی‌آید."""
    foe = rival(text)
    mine = (text or "").replace(foe.split(" ", 1)[-1], " ") if foe else text or ""
    name = next((c for words, c in _POWER if re.search(rf"\b(?:{words})\b[^.]{{0,30}}\b(?:power|energy|aura|fists?|sword|blade|attack|punch|magic|blast)\b|\b(?:power|energy|aura|magic|fists?|sword|blade)\s+(?:of|made\s+of|in)\s+(?:{words})\b", mine, re.I)), "blue")
    return RGB[name], RGB[_AGAINST[name]]


def name_of(rgb: list[int]) -> str:
    """نامِ انگلیسیِ یک رنگِ نیرو برای مدلِ عکس."""
    return next((n for n, c in RGB.items() if c == list(rgb)), "blue")


def settle(storyboard: dict, allowed: list[str] | None = None) -> int:
    """روشِ نماهای نبرد (درجا): نبردی که «ویدیو» یا «عکس» نوشته شده و صفحه‌اش اکشن را می‌پذیرد «action» می‌شود؛ «action» ِ بی نبرد ویدیو یا عکس. خروجی: چند نما عوض شد."""
    allowed, done = allowed or [], 0
    calm = next((t for t in ("wan_i2v", "parallax_25d", "still_kenburns") if t in allowed), "still_kenburns")
    for s in (sh for sc in storyboard.get("scenes", []) for sh in sc.get("shots", [])):
        text = " ".join(str(s.get(k) or "") for k in ("image_prompt", "motion"))
        fight, now = is_fight(text), s.get("technique")
        new = "action" if fight and "action" in allowed and now not in ("motion_graphics", "talking_video", "three_d") else calm if now == "action" and (not fight or "action" not in allowed) else now
        if new != now:
            s["technique"] = new
            done += 1
        if new == "action":
            s["duration_sec"] = max(3.0, min(12.0, float(s.get("duration_sec") or 5)))
    same_hero(storyboard)
    same_rival(storyboard)
    return done


_ANY = re.compile(r"\b(?:Main|Second|Third) character: ([^.]+)\.")
_HUMAN = re.compile(r"\b(?:m[ae]n|wom[ae]n|boys?|girls?|teenager|student|person)\b", re.I)
_UNSEEN = re.compile(r"\b(?:an?|the|his|her)\s+(?:unseen|invisible|unknown|off-?screen)\s+(?:enemy|opponent|foe|target|rival|attacker)\b", re.I)


def same_rival(storyboard: dict) -> int:
    """نمای اکشنی که حریفش ظاهر ندارد («an unseen enemy») همان جانور یا دیوی را می‌گیرد که در نماهای دیگرِ فیلم دیده شده، تا حریفِ نبرد همان باشد. خروجی: چند نما."""
    shots = [sh for sc in storyboard.get("scenes", []) for sh in sc.get("shots", [])]
    looks = [look for s in shots for look in _ANY.findall(s.get("image_prompt") or "") if not _HUMAN.search(look)]
    if not looks:
        return 0
    foe, done = max(looks, key=looks.count), 0
    for s in shots:
        text = s.get("image_prompt") or ""
        if s.get("technique") != "action" or foe in text:
            continue
        head, more = _MAIN.match(text), _ANY.findall(text)
        if len(more) > 1:                                                  # دو نفرِ دیگر در این نبردند
            continue
        text = f"{head[0].strip()} Second character: {foe}.{text[head.end():]}" if head else f"{text.rstrip()} The opponent is {foe}."
        s["image_prompt"] = _UNSEEN.sub("the opponent", text)
        done += 1
    return done


def same_hero(storyboard: dict) -> int:
    """نمای اکشنی که شخصیتش نوشته نشده همان شخصیتِ اصلیِ فیلم را می‌گیرد (پرتکرارترین «Main character: …» ِ نماهای دیگر)، تا وسطِ نبرد آدمِ دیگری نیاید. خروجی: چند نما."""
    shots = [sh for sc in storyboard.get("scenes", []) for sh in sc.get("shots", [])]
    named = [m[0] for s in shots for m in [_MAIN.match(s.get("image_prompt") or "")] if m]
    todo = [s for s in shots if s.get("technique") == "action" and not _MAIN.match(s.get("image_prompt") or "")] if named else []
    for s in todo:
        s["image_prompt"] = f"{max(named, key=named.count).strip()} {s.get('image_prompt') or ''}".strip()
    return len(todo)
