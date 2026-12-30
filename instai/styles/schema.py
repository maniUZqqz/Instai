"""کتابخانهٔ سبک و تم: واژگانِ مشترک و نرمال‌سازها. «سبک» یک ظاهر است (سطحِ واقع‌گرایی + سبکِ انیمیشنِ مشخص + تکه‌های پرامپتِ تصویر و ویدئو)؛ «تم» پالت، نور، حال‌وهوا و تایپوگرافی. هر واژهٔ تازه در واژگانِ حرکت باید در `remotion/src/kit/motion.ts` هم بیاید.

Style & theme library: shared vocabulary and normalisers.

A *style preset* describes a LOOK (realism level + concrete animation style + prompt fragments for image and video models).
A *theme* describes colour palette, lighting, mood and title/subtitle typography. A page picks one of each; both can be
duplicated, edited, added, exported and imported. Built-in entries live in code (read-only); user entries live in the database.

Licence note: prompt fragments never contain studio, artist, franchise or character names. Styles are described by generic
visual traits (line weight, shading, palette, motion) so that the output cannot be mistaken for a specific rights-holder's work.
"""
from __future__ import annotations

import re
from typing import Any

# The realism ladder, from photographic to abstract. `anime_like` = semi-real with anime traits (large eyes, painted shading).
REALISM = {
    "realistic": {"fa": "واقع‌گرا", "en": "Realistic", "order": 1},
    "semi_realistic": {"fa": "نیمه‌واقع‌گرا", "en": "Semi-realistic", "order": 2},
    "anime_like": {"fa": "شبیه انیمه", "en": "Anime-like", "order": 3},
    "anime": {"fa": "انیمه", "en": "Anime", "order": 4},
    "cartoon": {"fa": "کارتون ۲بعدی", "en": "2D cartoon", "order": 5},
    "cartoon_3d": {"fa": "سه‌بعدی / عروسکی", "en": "3D / puppet", "order": 6},
    "graphic": {"fa": "گرافیکی و ساده", "en": "Graphic & flat", "order": 7},
    "stylized_art": {"fa": "هنری و دست‌ساز", "en": "Stylised handmade", "order": 8},
}

FAMILIES = {
    "live_like": {"fa": "نمای زنده", "en": "Live-action look"},
    "illustration": {"fa": "تصویرسازی", "en": "Illustration"},
    "anime": {"fa": "انیمه", "en": "Anime"},
    "western_2d": {"fa": "کارتون غربی", "en": "Western 2D"},
    "cg_3d": {"fa": "سه‌بعدی (CG)", "en": "3D (CG)"},
    "stop_motion": {"fa": "استاپ‌موشن", "en": "Stop-motion"},
    "graphic": {"fa": "گرافیک متحرک", "en": "Motion graphics"},
    "handmade": {"fa": "دست‌ساز و هنری", "en": "Handmade / art"},
}

# Animation approach = how it MOVES (the owner asked "which animation style exactly").
ANIMATIONS = {
    "live_camera": {"fa": "حرکت دوربین سینمایی", "en": "Cinematic camera moves"},
    "limited_2d": {"fa": "انیمیشن محدود ۲بعدی (روی ۲ و ۳)", "en": "Limited 2D (on twos/threes)"},
    "full_2d": {"fa": "انیمیشن کامل و روان ۲بعدی", "en": "Full 2D (fluid)"},
    "rubber_hose": {"fa": "کش‌وقوسیِ قدیمی (rubber hose)", "en": "Rubber-hose bounce"},
    "cutout": {"fa": "برش کاغذی / عروسک لایه‌ای", "en": "Cut-out / layered puppet"},
    "motion_graphics": {"fa": "موشن‌گرافیک", "en": "Motion graphics"},
    "stop_motion": {"fa": "استاپ‌موشن (روی ۲ و ۴)", "en": "Stop-motion (on twos/fours)"},
    "cg_3d": {"fa": "سه‌بعدی کامپیوتری", "en": "3D CG"},
    "toon_3d": {"fa": "سه‌بعدی با سایه‌ی کارتونی", "en": "Toon-shaded 3D"},
    "painted_parallax": {"fa": "نقاشی متحرک با پارالاکس", "en": "Painted art with parallax"},
}

# The main browse axis of the art/animation style library (the owner's "main library"): where a look comes from.
GROUPS = {
    "cinematic": {"fa": "سینمایی و واقع‌نما", "en": "Cinematic & realistic", "order": 1},
    "anime_toon": {"fa": "انیمه و کارتون", "en": "Anime & cartoon", "order": 2},
    "hand_drawn": {"fa": "نقاشی و طراحیِ دست", "en": "Drawn & painted", "order": 3},
    "cg_3d": {"fa": "سه‌بعدی و CGI", "en": "3D & CGI", "order": 4},
    "craft": {"fa": "دست‌ساز و استاپ‌موشن", "en": "Handmade & stop-motion", "order": 5},
    "graphic_design": {"fa": "جنبش‌های گرافیکی", "en": "Graphic design movements", "order": 6},
    "motion_type": {"fa": "موشن و تایپوگرافی", "en": "Motion & typography", "order": 7},
    "retro_digital": {"fa": "رترو و دیجیتال", "en": "Retro & digital", "order": 8},
}

# What a look is good for: still images (keyframes, covers), video (holds together when an image-to-video model moves it),
# characters (one recognisable character can be drawn again and again in it).
SUITABILITY = ["image", "video", "character"]
ASPECTS = ["9:16", "1:1", "16:9", "4:5"]
BASE_MODELS = ["flux_dev", "sdxl_anime", "any"]
# Sampler hints are advice shown to the owner (and the step count is used); they never name a file the PC may not have.
GEN_FIELDS = {"model": "flux_dev", "alt_model": "", "lora": [], "sampler": "euler", "scheduler": "simple", "cfg": 1.0, "guidance": 3.5, "steps": 24, "aspect": "9:16"}

TECHNIQUES = ["still_kenburns", "parallax_25d", "puppet_2d", "motion_graphics", "wan_i2v", "wan_flf", "talking_video", "three_d", "action"]

STYLE_FIELDS = {
    "name_fa": "", "name_en": "", "description_fa": "", "description_en": "", "realism": "anime", "family": "anime", "animation": "limited_2d",
    "fps_feel": 12, "image_positive": "", "image_negative": "", "video_positive": "", "video_negative": "", "palette": [], "lighting": "",
    "mood": "", "techniques": ["still_kenburns", "parallax_25d"], "sample_prompt": "", "theme_key": "", "tags": [], "thumbnail_asset": None,
    "notes": "",
    # the art/animation library (v2): browse group, what it suits, generation hints and the pattern of the built-in preview picture
    "group": "", "suitability": ["image", "video", "character"], "gen": dict(GEN_FIELDS), "motif": "",
}
THEME_FIELDS = {
    "name_fa": "", "name_en": "", "description_fa": "", "description_en": "",
    # palette order: background, primary, secondary, accent, shadow, highlight
    "palette": [], "lighting": "", "mood": "", "prompt_fragment": "", "negative_fragment": "", "tags": [],
    "typography": {"title_weight": "bold", "title_case": "normal", "title_animation": "fade", "subtitle_color": "#FFFFFF",
                   "subtitle_outline": "#000000", "subtitle_position": "bottom", "subtitle_box_opacity": 0.0, "subtitle_size": 64},
    "notes": "",
}
PALETTE_ROLES = ["background", "primary", "secondary", "accent", "shadow", "highlight"]
TITLE_WEIGHTS = ["regular", "bold", "black"]
TITLE_CASES = ["normal", "upper", "lower"]
TITLE_ANIMATIONS = ["none", "fade", "pop", "slide", "typewriter"]
SUB_POSITIONS = ["bottom", "middle", "top"]

_KEY = re.compile(r"[^a-z0-9_]+")
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def slug(text: str, fallback: str = "preset") -> str:
    """متن را به کلیدِ انگلیسیِ کوتاه (حروف، عدد، _) تبدیل می‌کند."""
    s = _KEY.sub("_", (text or "").lower().strip()).strip("_")
    return (s or fallback)[:60]


def _str(v: Any, default: str = "") -> str:
    """مقدار را به رشتهٔ تمیز (یا پیش‌فرض) تبدیل می‌کند."""
    return default if v is None else str(v).strip()


def _str_list(v: Any, limit: int = 40) -> list[str]:
    """مقدار را به فهرستِ رشته‌های تمیز (تا سقف) تبدیل می‌کند."""
    if isinstance(v, str):
        v = re.split(r"[,\n،]", v)
    return [str(x).strip() for x in (v or []) if str(x).strip()][:limit]


def _palette(v: Any) -> list[str]:
    """پالت را به فهرستِ رنگ‌های معتبر `#rrggbb` تبدیل می‌کند."""
    out = []
    for c in v or []:
        c = str(c).strip()
        if _HEX.match(c):
            out.append(c.upper())
    return out[:8]


def normalize_style(data: dict | None) -> dict:
    """دیکشنریِ کامل و بی‌خطرِ سبک.

    Complete, safe style dict: unknown keys dropped, enums clamped, palette limited to valid hex colours."""
    d = data or {}
    out: dict[str, Any] = {}
    for k, default in STYLE_FIELDS.items():
        v = d.get(k, default)
        if k == "palette":
            v = _palette(v)
        elif k == "tags":
            v = _str_list(v)
        elif k == "techniques":
            v = [t for t in _str_list(v) if t in TECHNIQUES] or list(default)
        elif k == "fps_feel":
            try:
                v = max(4, min(60, int(v)))
            except (TypeError, ValueError):
                v = default
        elif k == "thumbnail_asset":
            v = int(v) if isinstance(v, (int, str)) and str(v).isdigit() else None
        elif k == "suitability":
            v = [x for x in _str_list(v) if x in SUITABILITY] or list(default)
        elif k == "gen":
            v = normalize_gen(v)
        elif k == "group":
            v = _str(v) if _str(v) in GROUPS else ""
        elif k == "motif":
            v = _KEY.sub("", _str(v).lower())[:24]
        else:
            v = _str(v, default if isinstance(default, str) else "")
        out[k] = v
    if out["realism"] not in REALISM:
        out["realism"] = "anime"
    if out["family"] not in FAMILIES:
        out["family"] = "anime"
    if out["animation"] not in ANIMATIONS:
        out["animation"] = "limited_2d"
    return out


def normalize_gen(v: Any) -> dict:
    """نکته‌های تولید: عددهای محدودشده، مدل‌ها و نسبت‌های شناخته‌شده و فهرستِ کوتاهِ توصیفِ LoRA.

    Generation hints: clamped numbers, known base models and aspects, a short list of LoRA descriptions. Never raises."""
    base = dict(GEN_FIELDS)
    d = v if isinstance(v, dict) else {}
    for k in ("sampler", "scheduler"):
        if _str(d.get(k)):
            base[k] = _str(d[k])[:32]
    if d.get("model") in BASE_MODELS:
        base["model"] = d["model"]
    base["alt_model"] = d["alt_model"] if d.get("alt_model") in BASE_MODELS else ""
    base["lora"] = [x[:120] for x in _str_list(d.get("lora"), 6)]
    if d.get("aspect") in ASPECTS:
        base["aspect"] = d["aspect"]
    for k, lo, hi, cast in (("cfg", 0.0, 30.0, float), ("guidance", 0.0, 30.0, float), ("steps", 4, 60, int)):
        try:
            base[k] = max(lo, min(hi, cast(d[k]))) if k in d else base[k]
        except (TypeError, ValueError):
            pass
    return base


def normalize_theme(data: dict | None) -> dict:
    """دادهٔ تم را به شکلِ کامل و امن درمی‌آورد (فیلدهای ناشناخته می‌افتند)."""
    d = data or {}
    out: dict[str, Any] = {}
    for k, default in THEME_FIELDS.items():
        v = d.get(k, default)
        if k == "palette":
            v = _palette(v)
        elif k == "tags":
            v = _str_list(v)
        elif k == "typography":
            base = dict(default)
            if isinstance(v, dict):
                base.update({kk: vv for kk, vv in v.items() if kk in default})
            for ck in ("subtitle_color", "subtitle_outline"):
                if not _HEX.match(str(base[ck])):
                    base[ck] = default[ck]
            if base["title_weight"] not in TITLE_WEIGHTS:
                base["title_weight"] = "bold"
            if base["title_case"] not in TITLE_CASES:
                base["title_case"] = "normal"
            if base["title_animation"] not in TITLE_ANIMATIONS:
                base["title_animation"] = "fade"
            if base["subtitle_position"] not in SUB_POSITIONS:
                base["subtitle_position"] = "bottom"
            try:
                base["subtitle_box_opacity"] = max(0.0, min(1.0, float(base["subtitle_box_opacity"])))
                base["subtitle_size"] = max(24, min(120, int(base["subtitle_size"])))
            except (TypeError, ValueError):
                base["subtitle_box_opacity"], base["subtitle_size"] = 0.0, 64
            v = base
        else:
            v = _str(v)
        out[k] = v
    return out


def subtitle_profile(theme: dict) -> dict:
    """بخشی از یک تم که مسیرِ رندر از قبل می‌فهمد.

    The part of a theme that the render path already understands: the `visual.subtitle` profile dict."""
    t = (theme or {}).get("typography") or {}
    return {"font": "Vazirmatn", "size": t.get("subtitle_size", 64), "color": t.get("subtitle_color", "#FFFFFF"),
            "outline": t.get("subtitle_outline", "#000000"), "position": t.get("subtitle_position", "bottom")}
