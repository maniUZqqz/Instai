"""غلط‌گیرِ متنِ شنیده‌شده: مدلِ متن املای درست را پیشنهاد می‌دهد و این‌جا فقط واژه‌ای پذیرفته می‌شود که **همان صدا** را دارد.

چرا (۱۴۰۵/۱۰/۰۸): مدلِ گفتار صدا را درست می‌شنود ولی هم‌آواها را غلط می‌نویسد: «قراعت، سبت، نواهی، خرشیدی، اتحامات» به جای «قرائت، ثبت، نواحی، خورشیدی، اتهامات». در زیرنویس زشت است و
در «تغییرِ صدا» همان غلط دوباره خوانده می‌شود. مدلِ متن غلط را از روی معنا می‌فهمد، ولی اگر آزاد باشد جمله را هم عوض می‌کند؛ پس هر پیشنهاد با کلیدِ صدا سنجیده می‌شود و حرفِ گوینده عوض نمی‌شود.
چطور: `question(texts)` پیامِ مدل، `answer(texts, reply)` تغییرهای پذیرفته، `apply(words, …)` همان تغییرها روی واژه‌های زمان‌دار (زمانِ هر واژه می‌ماند).
که صدا می‌زند: NM ← `services/editing/heard.py` (زیرنویس، کارگردان و «تغییرِ صدا»؛ فقط قاعدهٔ `pairs`)؛ InstAI ← `voicetone/revoice.py` (`mend`). این فایل در هر دو برنامه بایت‌به‌بایت یکی است: اول در NM عوض کنید.

Spelling of what the recogniser heard: a text model proposes, and only a word that sounds the same is accepted, so the speaker's words never change.
"""
import difflib
import json
import re

LINES, CHARS = 10, 700          # هر پرسش حداکثر این‌قدر، تا مدلِ کوچک چیزی را جا نیندازد
SYSTEM = ("تو ویراستارِ املای فارسی هستی. متن از روی صدا نوشته شده و واژه‌هایی دارد که درست شنیده شده ولی غلط نوشته شده‌اند: «قراعت» یعنی «قرائت»، «سبت شد» یعنی «ثبت شد»، «خرشید» یعنی «خورشید»، "
          "«در حیات خانه» یعنی «در حیاط خانه»، «ازام نیرو» یعنی «اعزام نیرو»، «اچناب نپذیر» یعنی «اجتناب‌ناپذیر».\n"
          "فقط املا، نیم‌فاصله و نقطه‌گذاری را درست کن. هیچ واژه‌ای را حذف، اضافه یا جابه‌جا نکن و واژه را با هم‌معنایش عوض نکن. واژهٔ گفتاری («می‌خوام»، «بودن») همان بماند. "
          "واژه‌ای که مطمئن نیستی همان بماند.\n"
          "جواب فقط JSON با همان شماره‌ها: {\"lines\": [{\"i\": 1, \"text\": \"…\"}]}")
SCHEMA = {"type": "object", "properties": {"lines": {"type": "array", "items": {"type": "object", "properties": {"i": {"type": "integer"}, "text": {"type": "string"}}, "required": ["i", "text"]}}},
          "required": ["lines"]}

_ONE = str.maketrans({"ي": "ی", "ك": "ک", "ۀ": "ه", "ة": "ه", "ص": "س", "ث": "س", "ذ": "ز", "ض": "ز", "ظ": "ز", "ط": "ت", "ح": "ه", "ق": "غ", "ع": "ا", "ئ": "ا", "ء": "ا", "أ": "ا", "إ": "ا", "آ": "ا", "ؤ": "و",
                      **{str(n): "۰۱۲۳۴۵۶۷۸۹"[n] for n in range(10)}})
_DROP = re.compile("[\u064b-\u0652\u0670\u0640\u200c-\u200f\\s]|[^\\w]")
_MARKS_END = re.compile(r"[.؟?!…]+$")
_NOT = re.compile(r"^(?:ن(?:می|خواه|باید|دار|بود|شد|کن|کرد|یست|رفت|ده|زن|گ[وی]|یا|ب)|بی(?=.{3}))")
_VERB = re.compile("^ن?می(?:[\u200c ]|$)|^نمی|^ن?گذا?شت")          # زمانِ فعل با یک حرف عوض می‌شود: «می‌شود/می‌شد»، «گذشت/گذاشت»
_DIGIT = re.compile(r"[0-9۰-۹]+")


def sound(word):
    """کلیدِ صدای یک واژه: هم‌آواها یکی، بی‌نقطه‌گذاری و بی‌نیم‌فاصله. «قرائت» و «قراعت» یک کلید دارند."""
    return re.sub(r"(.)\1+", r"\1", _DROP.sub("", str(word).translate(_ONE)))


def _frame(key):
    """استخوان‌بندیِ واژه: بی الف و واو و ی و «ه»ِ آخر (در فارسی نوشته می‌شوند ولی کوتاه یا بی‌صدا هستند)."""
    return re.sub("[اوی]", "", re.sub("ه$", "", key))


def _short(word):
    """کلیدِ واژهٔ کوتاه و فعل: فقط «ع» و همزه آزادند و «ه» و «ی»ِ آخر یکی‌اند («درجی حرارت» = «درجه»)؛ «شد» و «شود»، «بد» و «بود»، «غاره» و «غار» دو صدای جدا هستند ولی «بد» و «بعد» نزدیک‌اند."""
    return re.sub("(?<=.)(?:وی|[هی])$", "ه", sound(re.sub("[عئءأ]", "", str(word))))


def _far(a, b):
    """کمترین شمارِ حرفی که باید عوض شود."""
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        new = [i]
        for j, y in enumerate(b, 1):
            new.append(min(row[j] + 1, new[j - 1] + 1, row[j - 1] + (x != y)))
        row = new
    return row[-1]


def same_sound(heard, spelled):
    """آیا «spelled» فقط نوشتنِ درستِ همان چیزی است که شنیده شد؟ نفی، عدد و زمانِ فعل هرگز عوض نمی‌شود."""
    if _DIGIT.findall(sound(heard)) != _DIGIT.findall(sound(spelled)) or bool(re.search("[A-Za-z]", heard)) != bool(re.search("[A-Za-z]", spelled)):
        return False
    a, b, old, new = sound(heard), sound(spelled), heard.split(), spelled.split()
    verb = any(_VERB.match(w) for w in old + new)
    if a == b:
        return not verb or len(re.findall(r"نند\b", heard)) == len(re.findall(r"نند\b", spelled))
    if not a or not b or sum(bool(_NOT.match(sound(w))) for w in old) != sum(bool(_NOT.match(sound(w))) for w in new):
        return False
    if _short(heard) == _short(spelled):
        return True
    fa, fb = _frame(a), _frame(b)
    if min(len(fa), len(fb)) <= 2 or verb:
        return False
    if fa == fb:                                                # «موزره/مزرعه» آری، «کتاب/کتب» نه: الفِ خودِ واژه باید بماند؛ «ع» فقط سرِ واژه الف است
        return _far(a, b) <= 2 and (len(fa) >= 4 or len(re.findall(r"[اآ]|\bع", heard)) == len(re.findall(r"[اآ]|\bع", spelled)))
    return min(len(fa), len(fb)) >= 4 and fa[0] == fb[0] and fa[-1] == fb[-1] and _far(fa, fb) == 1 and _far(a, b) <= 2


def batches(texts):
    """متن‌ها را به پرسش‌های کوچک می‌شکند: فهرستِ شماره‌ها."""
    out, size = [[]], 0
    for i, t in enumerate(texts):
        if out[-1] and (len(out[-1]) >= LINES or size + len(t) > CHARS):
            out.append([])
            size = 0
        out[-1].append(i)
        size += len(t)
    return [b for b in out if b]


def question(texts, only):
    """پیام‌های یک پرسش برای مدلِ متن. ورودی: همهٔ متن‌ها و شمارهٔ متن‌های همین پرسش."""
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": json.dumps({"lines": [{"i": i + 1, "text": texts[i]} for i in only]}, ensure_ascii=False)}]


def read(reply):
    """جوابِ مدل (متن یا دیکشنری) ⇐ {شماره: متن}؛ جوابِ خراب ⇐ خالی."""
    try:
        data = reply if isinstance(reply, dict) else json.loads(re.search(r"\{.*\}", str(reply), re.S).group(0))
        return {int(x["i"]) - 1: str(x["text"]) for x in data["lines"] if isinstance(x, dict) and "i" in x and "text" in x}
    except (AttributeError, KeyError, TypeError, ValueError):
        return {}


def pairs(heard, new, i1, i2, j1, j2):
    """در یک تکهٔ ناهمسان، کدام واژه‌های شنیده همان کدام واژه‌های پیشنهادی‌اند: [(از، چند تا، از، چند تا)]. اول همهٔ تکه با هم، وگرنه یک‌به‌یک، چندبه‌یک یا یک‌به‌دو؛ هر چه هم‌صدا نبود نمی‌آید."""
    if same_sound(" ".join(heard[i1:i2]), " ".join(new[j1:j2])):
        return [(i1, i2 - i1, j1, j2 - j1)]
    out, at, j = [], i1, j1
    while j < j2:
        hit = next(((k, n, j, m) for k in range(at, i2) for n, m in ((1, 1), (2, 1), (3, 1), (1, 2)) if k + n <= i2 and j + m <= j2 and (
            same_sound(" ".join(heard[k:k + n]), " ".join(new[j:j + m]))
            or n == m == 1 and heard[k + 1:k + 2] == ["و"] and sound(heard[k]) == sound(new[j]) + "و")), None)   # «باقو و» ⇐ «باغ و»: همان یک «و» است
        if hit:
            out.append(hit)
            at = hit[0] + hit[1]
        j += hit[3] if hit else 1
    return out


def changes(heard, spelled):
    """تغییرهای پذیرفته میانِ واژه‌های شنیده‌شده و متنِ پیشنهادی: [(از، تا، [واژه‌های تازه])]؛ هر چه هم‌صدا نباشد دور ریخته می‌شود."""
    new = [w for w in str(spelled).split() if sound(w)]
    a, b = [sound(w) for w in heard], [sound(w) for w in new]
    out = []

    def one(i, word):
        """یک واژه در برابرِ یک واژه؛ نقطهٔ پایانِ جمله هم می‌آید و نقطه‌ای که شنیده شده بود می‌ماند."""
        end = _MARKS_END.search(word) or _MARKS_END.search(heard[i])
        plain = word.strip("،,؛;:.؟?!…»«\"'()")
        if plain and plain + (end.group(0) if end else "") != heard[i]:
            out.append((i, i + 1, [plain + (end.group(0) if end else "")]))

    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            for k in range(i2 - i1):
                one(i1 + k, new[j1 + k])
        elif op == "replace":
            for k, n, j, m in pairs(heard, new, i1, i2, j1, j2):
                if n == m == 1:
                    one(k, new[j])
                else:
                    out.append((k, k + n, [w.strip("،,؛;:»«\"'()") or w for w in new[j:j + m]]))
    return out


def apply(words, edits, text="w", start="s", end="e"):
    """تغییرها روی واژه‌های زمان‌دار؛ چند واژه که یکی شد همهٔ بازه را می‌گیرد و یکی که چند تا شد بازه را به نسبتِ طول قسمت می‌کند."""
    out, at = [], 0
    for i, j, new in sorted(edits):
        out += words[at:i]
        t0, t1, total = words[i][start], words[j - 1][end], sum(map(len, new)) or 1
        for w in new:
            t = t0 + (t1 - t0) * len(w) / total
            out.append({**words[i], text: w, start: round(t0, 3), end: round(t, 3)})
            t0 = t
        out[-1][end] = t1
        at = j
    return out + words[at:]


def mend(words, ask, text="w", start="s", end="e", lines=None):
    """همهٔ واژه‌های یک ضبط ⇐ همان با املای درست. `ask(messages, schema)` مدلِ متن را صدا می‌زند و جوابش را می‌دهد؛ خطای مدل ⇐ همان واژه‌ها.

    `lines`: مرزِ جمله‌ها [(از، تا)]؛ داده نشود، سرِ مکث‌های بیش از نیم ثانیه و هر ۲۵ واژه بریده می‌شود. خروجی: (واژه‌ها، شمارِ واژه‌های درست‌شده)."""
    if not words or not any(re.search("[\u0600-\u06ff]", w[text]) for w in words):
        return words, 0
    if lines is None:
        cuts = [0]
        for k in range(1, len(words)):
            if words[k][start] - words[k - 1][end] > 0.5 or _MARKS_END.search(words[k - 1][text]) or k - cuts[-1] >= 25:
                cuts.append(k)
        lines = list(zip(cuts, cuts[1:] + [len(words)]))
    texts, edits = [" ".join(w[text].strip() for w in words[i:j]) for i, j in lines], []
    for only in batches(texts):
        said = read(ask(question(texts, only), SCHEMA))        # همهٔ دسته با هم سنجیده می‌شود: مدل گاهی دو خط را یکی می‌کند و شماره‌ها جابه‌جا می‌شود
        i, j = lines[only[0]][0], lines[only[-1]][1]
        edits += [(i + x, i + y, new) for x, y, new in changes([w[text].strip() for w in words[i:j]], " ".join(said[n] for n in sorted(said)))]
    fixed = sum(1 for i, j, new in edits if "".join(map(sound, new)) and _DROP.sub("", "".join(new)) != _DROP.sub("", "".join(w[text] for w in words[i:j])))
    return apply(words, edits, text, start, end), fixed
