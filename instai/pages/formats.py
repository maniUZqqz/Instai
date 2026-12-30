"""ثبتِ فرمت‌ها: پلتفرم به سه فرمتِ آغازین محدود نیست. هر فرمت پیش‌فرض‌های ویزارد، فن‌های پیش‌فرض و پرچم‌های سیاستِ محتوا را اعلام می‌کند؛ فرمتِ تازه = یک ورودی در `FORMATS` و ویزارد، برنامه‌ریز و اعلان‌های سیاست خودکار آن را برمی‌دارند.

Format registry: the platform is not limited to the three launch formats. Each format declares its wizard defaults,
default techniques and content-policy flags. Add a format here and the wizard, planner and policy notices pick it up."""
from __future__ import annotations

ANIME = "anime_whatif"
CHARACTER = "recurring_character"
EXPLAINER = "concept_explainer"
CUSTOM = "custom"
MINISERIES = "mini_series_channel"
CHOICE = "choice_story"

FORMATS: dict[str, dict] = {
    ANIME: {
        "label_fa": "انیمه «چه می‌شد اگر…»", "label_en": "Anime What-If",
        "description_fa": "یک داستان را با تغییر یک رویداد کلیدی بازروایت می‌کند: تصمیم دیگر، نقش جابه‌جا، پایان متفاوت.",
        "needs": ["premise", "branch_point", "alternative_timeline", "characters", "episode_goals", "cliffhangers"],
        "default_techniques": ["still_kenburns", "parallax_25d", "wan_i2v", "action"],
        "default_series": {"episodes": 5, "episode_length_sec": 45},
        "policy": {"original_default": True, "fan_notice": True, "sourced": False, "synthetic_presenter_only": False},
        "idea_hint_fa": "مثلاً: اگر قهرمانِ جهانی خیالی در لحظه‌ی نبرد آخر متحدش را نجات نمی‌داد…",
        "description_en": 'Retells a story with one key event changed: another decision, a swapped role, a different ending.', "idea_hint_en": 'e.g. what if the hero had not saved their ally in the final battle...',
    },
    CHARACTER: {
        "label_fa": "شخصیت کارتونیِ تکرارشونده", "label_en": "Recurring 2D character",
        "description_fa": "یک شخصیت ثابت در موقعیت‌های مختلف: کمدی روزمره، فعالیت‌ها، شوخی‌های تکرارشونده و داستان کوتاه.",
        "needs": ["characters", "reference_sheet", "voice", "recurring_jokes", "backgrounds"],
        "default_techniques": ["puppet_2d", "still_kenburns"],
        "default_series": {"episodes": 6, "episode_length_sec": 30},
        "policy": {"original_default": True, "fan_notice": False, "sourced": False, "synthetic_presenter_only": False},
        "idea_hint_fa": "مثلاً: یک گربه‌ی کارتونی که هر روز با یک وسیله‌ی خانگی دردسر پیدا می‌کند.",
        "description_en": 'One steady character in many situations: everyday comedy, activities, running gags and short stories.', "idea_hint_en": 'e.g. a cartoon cat who gets into trouble with a household gadget every day.',
    },
    EXPLAINER: {
        "label_fa": "توضیح مفاهیم", "label_en": "Concept explainer",
        "description_fa": "مجری (کارتونی ۲بعدی، سه‌بعدی سبک‌دار یا واقع‌نما در صورت مجاز بودن) مفاهیم سخت را ساده توضیح می‌دهد؛ با منبع و راستی‌آزمایی.",
        "needs": ["research", "sources", "analogies", "visual_metaphors", "fact_check"],
        "default_techniques": ["motion_graphics", "still_kenburns", "puppet_2d"],
        "default_series": {"episodes": 5, "episode_length_sec": 60},
        "policy": {"original_default": False, "fan_notice": False, "sourced": True, "synthetic_presenter_only": True},
        "idea_hint_fa": "مثلاً: سرمایه‌داری چیست؟ چندجهانی در فیزیک یعنی چه؟ فاشیسم چگونه تعریف می‌شود؟",
        "description_en": 'A presenter (2D cartoon, stylised 3D, or a real-looking presenter where permitted) explains hard ideas simply, with sources and fact-checking.', "idea_hint_en": 'e.g. what is capitalism? what does multiverse mean in physics? how is fascism defined?',
    },
    MINISERIES: {
        "label_fa": "کانال مینی‌سریال", "label_en": "Mini-series channel",
        "description_fa": "قسمت‌های کوتاه با شخصیت‌های اورجینالِ تکرارشونده، قلاب در ثانیه‌های اول، پایان باز و برنامهٔ انتشار ثابت (مثل سریال‌های آدمک چوبی).",
        "needs": ["characters", "season_plan", "cliffhangers", "schedule"],
        "default_techniques": ["puppet_2d", "still_kenburns"],
        "default_series": {"episodes": 8, "episode_length_sec": 30},
        "policy": {"original_default": True, "fan_notice": False, "sourced": False, "synthetic_presenter_only": False},
        "idea_hint_fa": "مثلاً: یک آدمک چوبیِ آبی که هر هفته از جایی تازه فرار می‌کند و هر قسمت با یک سؤال تمام می‌شود.",
        "description_en": 'Short episodes with recurring ORIGINAL characters, a hook in the first seconds, an open ending and a fixed posting schedule (the stick-figure series format).', "idea_hint_en": 'e.g. a blue stick figure who escapes from somewhere new every week, each episode ending on a question.',
    },
    CHOICE: {
        "label_fa": "داستان تعاملی (انتخابی)", "label_en": "Interactive choice story",
        "description_fa": "داستان شاخه‌شاخه برای اینستاگرام: هر پست با چند انتخاب تمام می‌شود («اگر الف را بزنی برو پست ۷»). شماره‌ها خودکار و درست می‌شوند.",
        "needs": ["characters", "branch_graph", "numbering", "endings"],
        "default_techniques": ["still_kenburns"],
        "default_series": {"episodes": 1, "episode_length_sec": 30},
        "policy": {"original_default": True, "fan_notice": False, "sourced": False, "synthetic_presenter_only": False},
        "idea_hint_fa": "مثلاً: فرار از زندان؛ هر پست دو راه جلوی بازیکن می‌گذارد و بعضی راه‌ها زود به پایان بد می‌رسند.",
        "description_en": 'A branching story for Instagram: each post ends with choices ("if you choose A go to post 7"). The post numbers are planned and filled in for you.', "idea_hint_en": 'e.g. a prison escape; each post gives two ways on and some lead quickly to a bad ending.',
    },
    CUSTOM: {
        "label_fa": "قالب دلخواه", "label_en": "Custom",
        "description_fa": "قالب عمومی برای ایده‌هایی که در سه قالب بالا نمی‌گنجد.",
        "needs": ["premise", "characters"],
        "default_techniques": ["still_kenburns", "parallax_25d"],
        "default_series": {"episodes": 5, "episode_length_sec": 45},
        "policy": {"original_default": True, "fan_notice": False, "sourced": False, "synthetic_presenter_only": False},
        "idea_hint_fa": "ایده‌ی خودتان را بنویسید.",
        "description_en": 'A general format for ideas that do not fit the three above.', "idea_hint_en": 'Write your own idea.',
    },
}

FAN_NOTICE_FA = ("هشدار: استفاده از شخصیت‌ها، نام‌ها یا آثار هنریِ یک فرانچایز، حق تجاری به شما نمی‌دهد و ممکن است باعث ادعای کپی‌رایت "
                 "یا حذف محتوا در شبکه‌های اجتماعی شود. حالت پیش‌فرض: شخصیت‌های اورجینال و جهان‌های «الهام‌گرفته».")
EXPLAINER_NOTICE_FA = ("محتوای ایدئولوژی، سیاست، تاریخ و علم باید بی‌طرف و مستند باشد؛ ادعاهای مناقشه‌برانگیز برچسب می‌خورند و منابع کنار قسمت ذخیره می‌شوند.")
PRESENTER_NOTICE_FA = "مجریِ واقع‌نما فقط با هویت ساختگی یا با رضایت صاحب چهره مجاز است؛ تقلید از افراد واقعی ممنوع است."

FAN_NOTICE_EN = ("Warning: using a franchise's characters, names or artwork does not give you commercial rights and may cause copyright claims or "
                 "takedowns on social networks. Default: original characters and 'inspired-by' worlds.")
EXPLAINER_NOTICE_EN = ("Ideology, politics, history and science content must be neutral and sourced; contested claims are labelled and the sources are stored with the episode.")
PRESENTER_NOTICE_EN = "A real-looking presenter is allowed only with a synthetic identity or with the face owner's consent; imitating real people is forbidden."


class _LiveStyles(list):
    """`formats.STYLES`: پریست‌های سبکِ داخلی به‌علاوهٔ آنچه مالک ساخته (دیتابیس)، که هنگامِ پیمایش خوانده می‌شود.

    `formats.STYLES`: the built-in style presets plus the owner's own (database), looked up at iteration time.

    Production code finds a page's style with `next(s["prompt"] for s in formats.STYLES if s["key"] == style_key)`; iterating a live
    list means presets the owner adds or duplicates in the library work there without any change to that code.
    """

    def __iter__(self):
        """سبک‌های زندهٔ کتابخانه (داخلی + مالک) را برمی‌شمرد."""
        from instai.styles import library

        try:
            return iter(library.live_style_entries())
        except Exception:  # noqa: BLE001 - the registry must never break a page
            return iter(list.__iter__(self))

    def __len__(self):
        """شمارِ سبک‌های کتابخانه."""
        return len(list(iter(self)))


STYLES = _LiveStyles()

PRESETS = {
    # هر حالت چه می‌گذارد: `pages/presets.py`. جمله‌ها باید دقیقاً همان را بگویند
    "preview": {"label_fa": "پیش‌نمایش سریع", "note_fa": "همهٔ نماها عکسِ متحرک‌اند؛ کلیپِ ویدیوییِ هوش مصنوعی و مجری ساخته نمی‌شود. سریع‌ترین راه.",
                "label_en": "Quick", "note_en": "Every shot is a moving picture: no AI video clips and no presenter. The fastest way."},
    "balanced": {"label_fa": "متعادل", "note_fa": "روش‌های معمولِ قالبِ صفحه؛ اول پیش‌نمایش و بعد نسخهٔ نهایی.",
                 "label_en": "Balanced", "note_en": "The usual techniques of the page's format; a preview first, then the final version."},
    "quality": {"label_fa": "کیفیت بالا", "note_fa": "نماهای متحرک با مدلِ ویدیو هم مجاز می‌شود؛ ساختِ هر قسمت بسیار طولانی‌تر است.",
                "label_en": "High quality", "note_en": "Shots animated by the video model are allowed too; each episode takes far longer."},
    "overnight": {"label_fa": "شبانه", "note_fa": "مثلِ کیفیت بالا؛ و در ساختِ خودکار، نسخهٔ نهایی فقط از ساعتِ ۲۲ تا ۷ ساخته می‌شود.",
                  "label_en": "Overnight", "note_en": "As high quality; automatic final versions are built only between 22:00 and 07:00."},
}


def get_format(key: str) -> dict:
    """تعریفِ یک فرمت را با کلید می‌دهد (ناشناخته ⇐ custom)."""
    return FORMATS.get(key) or FORMATS[CUSTOM]


def choices() -> list[tuple[str, str]]:
    """فهرستِ (کلید، برچسبِ انگلیسی) فرمت‌ها برای فیلدِ مدل."""
    return [(k, v["label_en"]) for k, v in FORMATS.items()]


def public_registry() -> dict:
    """ثبتِ عمومیِ فرمت‌ها، سبک‌ها و پیش‌تنظیم‌ها برای رابط (ویزارد)."""
    return {"formats": [{"key": k, **v} for k, v in FORMATS.items()], "styles": list(STYLES), "presets": PRESETS,
            "notices": {"fan": FAN_NOTICE_FA, "explainer": EXPLAINER_NOTICE_FA, "presenter": PRESENTER_NOTICE_FA},
            "notices_en": {"fan": FAN_NOTICE_EN, "explainer": EXPLAINER_NOTICE_EN, "presenter": PRESENTER_NOTICE_EN}}
