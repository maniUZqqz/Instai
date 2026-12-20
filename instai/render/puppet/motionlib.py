"""کتابخانهٔ حرکتِ طبیعی برای عروسک: کلیپ‌های واقعیِ موشن‌کپچر/دست‌کلیدی از کتابخانهٔ مشترکِ حرکتِ NMarketing، به قراردادِ عروسک تبدیل‌شده.

Natural motion library for the puppet: real motion-capture / keyframed clips from NMarketing's shared motion library, converted to the puppet convention.

NMarketing (the sibling product on this server) keeps one library of motion clips (CMU mocap, 100STYLE, Quaternius CC0, NM originals; every clip carries its
licence and attribution) and serves each one as a 2D puppet pose sequence: GET /api/v1/motionlib/clips/<slug>/pose2d/?fps=12 with an X-Api-Key.
This module fetches such a clip, caches it on disk (so a render never depends on the network) and registers it in ``motions.MOTIONS`` as ``lib:<slug>``,
the same {"duration", "loop", "tracks", "root_speed"} shape the hand-tuned motions use - so Timeline/talk_timeline/renderer need no change.

پیکربندی (محیط یا تنظیماتِ Django، همه اختیاری): NM_MOTIONLIB_URL (مثلاً http://127.0.0.1:8040) و NM_MOTIONLIB_KEY.
بدونِ نشانی این ماژول خاموش است (``enabled()`` = False) و ``motion_for`` همان حرکتِ داخلی را برمی‌گرداند: هیچ‌چیزِ این‌جا رندر را خراب نمی‌کند.
Configuration (environment or Django settings, all optional): NM_MOTIONLIB_URL (e.g. http://127.0.0.1:8040), NM_MOTIONLIB_KEY.
Without a URL the module is simply off (``enabled()`` is False) and ``motion_for`` returns the built-in motion: nothing here can break a render.
Adapted idea: NMarketing apps/motionlib (public contract: docs/ARCHITECTURE-fa.md there); no NMarketing code is imported.

نمادهای اصلی: LIBRARY_FOR، enabled()، fetch_pose2d()، to_motion()، load()، register()، motion_for()، attributions().
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path

from . import motions

ENV_URL = "NM_MOTIONLIB_URL"
ENV_KEY = "NM_MOTIONLIB_KEY"
PREFIX = "lib:"
#: حرکتِ داخلی ⇒ شناسهٔ کلیپِ جایگزینِ طبیعی در کتابخانه؛ اولین کلیپِ در دسترس برنده است، وگرنه حرکتِ داخلی می‌ماند
#: built-in motion name -> library clip slug (natural replacement); first reachable one wins, otherwise the built-in motion stays
LIBRARY_FOR = {
    "idle": ("nm_idle_neutral", "ual_idle_loop"),
    "talk": ("nm_talk_open_palms", "ual_idle_talking_loop"),
    "walk": ("ual_walk_formal_loop", "ual_walk_loop"),
    "wave": ("nm_wave_hello",),
    "point": ("nm_point_forward",),
    "nod": ("nm_nod_yes",),
    "shake": ("nm_shake_no",),
    "react": ("nm_cheer_arms_up",),
    "sit": ("ual_sitting_idle_loop",),
}
_SLUG = re.compile(r"^[a-z0-9][a-z0-9_\-]{1,78}$")


def _setting(name: str) -> str:
    """مقدارِ یک تنظیم: اول متغیرِ محیط، سپس تنظیماتِ Django (اگر داخلِ برنامه اجرا شود)؛ نبود ⇒ ''.

    Environment first, then Django settings (when running inside the app)."""
    v = os.environ.get(name, "")
    if v:
        return v.strip()
    try:
        from django.conf import settings

        return str(getattr(settings, name, "") or "").strip()
    except Exception:  # noqa: BLE001 - no Django configured (plain script / test)
        return ""


def base_url() -> str:
    """نشانیِ پایهٔ NMarketing بدونِ «/» آخر؛ تنظیم‌نشده ⇒ ''.

    NMarketing's base URL without a trailing slash; '' when not configured."""
    return _setting(ENV_URL).rstrip("/")


def enabled() -> bool:
    """روشن است اگر نشانیِ کتابخانه تنظیم شده باشد.

    True when a library URL is configured."""
    return bool(base_url())


def cache_dir() -> Path:
    """پوشهٔ کَشِ روی دیسکِ کلیپ‌های تبدیل‌شده (<data>/motionlib)؛ اگر نباشد ساخته می‌شود.

    On-disk cache of converted clips (<data>/motionlib)."""
    try:
        from django.conf import settings

        root = Path(settings.DATA_DIR)
    except Exception:  # noqa: BLE001
        root = Path(os.environ.get("INSTAI_DATA_DIR") or Path.cwd() / "data")
    d = root / "motionlib"
    d.mkdir(parents=True, exist_ok=True)
    return d


class LibraryError(RuntimeError):
    """کتابخانه کلیپِ قابلِ استفاده نداد (شبکه، کلید، شناسهٔ ناشناخته، پاسخِ خراب).

    The library could not give a usable clip (network, auth, unknown slug, malformed answer)."""


def fetch_pose2d(slug: str, *, yaw: float = 0.0, fps: float = 12.0, timeout: float = 15.0) -> dict:
    """پاسخِ pose2d ِ یک کلیپ را از NMarketing می‌گیرد (GET با X-Api-Key). خطا ⇒ LibraryError (هرگز خطای خامِ urllib).

    GET the pose2d answer of one clip. Raises LibraryError (never a raw urllib error)."""
    if not _SLUG.match(slug or ""):
        raise LibraryError("bad clip slug")
    if not enabled():
        raise LibraryError("NM_MOTIONLIB_URL is not set")
    url = f"{base_url()}/api/v1/motionlib/clips/{slug}/pose2d/?yaw={yaw}&fps={fps}"
    req = urllib.request.Request(url, headers={"X-Api-Key": _setting(ENV_KEY), "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 - the URL comes from our own settings
            return json.loads(r.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise LibraryError(f"library unreachable: {e}") from e


def to_motion(payload: dict, *, loop: bool | None = None) -> dict:
    """پاسخِ pose2d ⇒ حرکتِ عروسک (تابعِ خالص، بی‌شبکه). کی‌فریم‌های متراکم آسانیِ خطی دارند (نمونه‌های ۱۲ بر ثانیه‌اند)؛
    کانال‌هایی که هرگز تکان نمی‌خورند حذف می‌شوند تا ریگِ نیم‌تنه ساق‌ها را مثلِ حرکت‌های داخلی نادیده بگیرد. پاسخِ خراب ⇒ LibraryError.

    Convert a pose2d answer to a puppet motion. Pure function (no network).
    Dense keyframes use linear easing (they are already 12 fps samples). Parts/channels that never move are dropped, so a bust-only rig ignores the
    leg tracks exactly as for the built-in motions. Raises LibraryError on a malformed payload.
    """
    kfs = payload.get("keyframes") if isinstance(payload, dict) else None
    if not kfs or not isinstance(kfs, list):
        raise LibraryError("no keyframes")
    fps = float(payload.get("fps") or 12.0)
    tracks: dict[str, dict[str, list]] = {}
    for k in kfs:
        t = float(k["t"])
        for part, ch in (k.get("pose") or {}).items():
            for chan in ("rot", "dx", "dy"):
                if chan in ch:
                    tracks.setdefault(part, {}).setdefault(chan, []).append((round(t, 4), float(ch[chan]), "linear"))
    for part in list(tracks):
        for chan in list(tracks[part]):
            vals = [v for _, v, _ in tracks[part][chan]]
            if max(vals) - min(vals) < 0.05 and abs(vals[0]) < 0.05:
                del tracks[part][chan]
        if not tracks[part]:
            del tracks[part]
    is_loop = bool(payload.get("loopable")) if loop is None else bool(loop)
    last = float(kfs[-1]["t"])
    motion = {"duration": round(last + (1.0 / fps if is_loop else 0.0), 4), "loop": is_loop, "tracks": tracks}
    rs = float(payload.get("root_speed_px") or 0.0)
    if rs > 1.0 and not payload.get("in_place", True):
        motion["root_speed"] = rs
    motion["license"] = {"licence": payload.get("licence", ""), "attribution": payload.get("attribution", "")}
    return motion


def _cache_file(slug: str) -> Path:
    """مسیرِ فایلِ کَشِ یک کلیپ (<کَش>/<slug>.pose2d.json).

    Cache file of one clip."""
    return cache_dir() / f"{slug}.pose2d.json"


def load(slug: str, *, refresh: bool = False) -> dict:
    """حرکتِ تبدیل‌شدهٔ یک کلیپ: اول کَش، سپس شبکه (و کَش نوشته می‌شود). خطا ⇒ LibraryError.

    Converted motion of a clip: cache first, then the network (and the cache is written). Raises LibraryError."""
    f = _cache_file(slug)
    if f.exists() and not refresh:
        return to_motion(json.loads(f.read_text(encoding="utf-8")))
    payload = fetch_pose2d(slug)
    f.write_text(json.dumps(payload), encoding="utf-8")
    return to_motion(payload)


def register(slug: str, *, refresh: bool = False) -> str:
    """کلیپ را قابلِ پخش می‌کند و نامِ حرکتِ «lib:<slug>» را برمی‌گرداند (در Timeline قابلِ استفاده). اثرِ جانبی: motions.MOTIONS. خطا ⇒ LibraryError.

    Make clip `slug` playable: returns the motion name 'lib:<slug>' (usable in Timeline specs). Raises LibraryError."""
    name = PREFIX + slug
    if name not in motions.MOTIONS or refresh:
        motions.MOTIONS[name] = load(slug, refresh=refresh)
    return name


def motion_for(builtin: str) -> str:
    """جایگزینِ طبیعیِ کتابخانه برای یک حرکتِ داخلی اگر در دسترس باشد، وگرنه همان نامِ داخلی (هرگز خطا نمی‌دهد).
    جایگزینِ یک حرکتِ «پایه» (idle/walk/sit) در motions.BASE_MOTIONS هم ثبت می‌شود (اثرِ جانبی).

    The natural library replacement of a built-in motion when available, else the built-in name itself (never raises).
    The replacement of a base motion (idle/walk/sit) is added to motions.BASE_MOTIONS too."""
    if not enabled():
        return builtin
    for slug in LIBRARY_FOR.get(builtin, ()):
        try:
            name = register(slug)
        except LibraryError:
            continue
        if builtin in motions.BASE_MOTIONS:
            motions.BASE_MOTIONS.add(name)
        return name
    return builtin


def attributions() -> list[dict]:
    """مجوز و ذکرِ منبعِ همهٔ حرکت‌های کتابخانه که در این فرایند ثبت شده‌اند (برای تیتراژِ قسمت).

    Licence + attribution of every library motion registered in this process (to credit them in the episode credits)."""
    out = []
    for name, m in motions.MOTIONS.items():
        if name.startswith(PREFIX) and m.get("license"):
            out.append({"motion": name, **m["license"]})
    return out
