"""آزمونِ لحن روی MOSS-TTSِ واقعی (رایانهٔ پردازش) برای InstAI، در دو گام با همان کدِ تولیدی: `plan` و `report`.

۱) `plan` (روی هر رایانه‌ای که InstAI دارد): از صدای مرجعِ خنثی (`--ref`، مثلاً `mana-cc0.wav` با مجوزِ CC0) برای هر احساس یک «نمونهٔ مرجعِ
   همان احساس» می‌سازد (همان پس‌پردازشِ `render/prosody.py` با اثرِ کاملِ احساس — جانشینِ ضبطِ واقعیِ مالک) و `plan.json` را در قالبِ
   `processing/audio/tone_probe.py` ِ NMarketing می‌نویسد. هر احساس × هر شدت دو ردیف دارد: «بی‌نمونه» (فقط دمای نمونه‌برداری) و «با نمونه»
   (`reference_file`). موتورِ MOSS در هر دو محصول یکی است (همان سرور: متن + صدای مرجع + دما)؛ پس آزمون روی گره با همان ابزارِ گره اجرا می‌شود.
۲) `report`: فایل‌های برگشته را با `prosody.analyze` و شیبِ طیفی می‌سنجد، پس‌پردازشِ تولیدی را (`plan.split_for_engine("moss", …)`؛
   با نمونه = نیمِ اثر) اعمال می‌کند و برای هر ردیف می‌گوید هر محور (سرعتِ گفتار، زیروبمی، روشنی، بلندی) در جهتِ درست رفته یا نه؛
   همچنین «اثرِ خودِ نمونه» (خامِ با‌نمونه در برابرِ خامِ بی‌نمونه) را جدا گزارش می‌کند.

Tone check of InstAI on the REAL MOSS-TTS of the processing PC, in two steps that use the production code:
  python scripts/voicetone_moss_probe.py plan   --ref mana-cc0.wav --out probe-dir [--emotions excited,sad,calm,warm] [--intensities 0.5,1.0]
  (on the node)  venvs\\moss-tts\\Scripts\\python.exe tone_probe.py --plan probe-dir\\plan.json --out out-dir --wait-idle
  python scripts/voicetone_moss_probe.py report --dir out-dir --plan probe-dir/plan.json [--out report.json]
  python scripts/voicetone_moss_probe.py summary --reports r1.json r2.json ...          (several voices / sentences / seeds -> medians)
Nothing here talks to the database or the network.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

DEFAULT_TEXT = "سلام! محصول تازهٔ ما همین امروز رسیده و می‌توانید با ارسال رایگان سفارش بدهید."
DEFAULT_EMOTIONS = "excited,sad,calm,warm"
DEFAULT_INTENSITIES = "0.5,1.0"
#: کوچک‌ترین اندازه‌ای که هر محور باید داشته باشد تا «ادعا» شمرده و سنجیده شود (کمتر ⇒ بررسی نمی‌شود)
MIN_CLAIM = {"rate_pct": 3.0, "pitch_st": 0.5, "bright_db": 1.0, "loud_db": 1.0}
FRACTION = 0.25          # مثلِ NMarketing: جهت درست و دست‌کم ¼ِ اندازهٔ اسمی


def _plan_for(emotion: str, intensity: float):
    """`TonePlan` ِ تولیدی برای یک احساس و شدت."""
    from instai.voicetone import plan as tone_plan

    return tone_plan.build_plan({"emotion": emotion, "intensity": intensity})


def spectral_tilt_db(path: Path) -> float:
    """شیبِ طیفی (dB): «روشنیِ» صدا، با همان سنجهٔ خودِ پس‌پردازش (`prosody.spectral_tilt`: بالای ۳kHz در برابرِ ۸۰Hz تا ۳kHz) و همان سنجهٔ NMarketing.

    ۰٫۳۲: تا پیش از این، این ابزار سنجهٔ دیگری داشت (۳۰۰ تا ۳۰۰۰Hz و فقط قاب‌های بلند)؛ آن سنجه قفسهٔ بمِ ۲۰۰Hz ِ «گرم» و هارمونیکِ اصلیِ صدای زن
    (حدودِ ۲۲۰Hz) را اصلاً نمی‌دید، پس با کنترلِ تولید هم‌خوان نبود. سنجهٔ قدیمی برای مقایسه در `narrow_tilt_db` گزارش می‌شود."""
    from instai.render import prosody

    t = prosody.spectral_tilt(*prosody.read_wav(path))
    return round(t, 2) if t is not None else 0.0


def narrow_tilt_db(path: Path) -> float:
    """سنجهٔ قدیمیِ روشنی (تا ۰٫۳۱): بالای ۳kHz نسبت به ۳۰۰ تا ۳۰۰۰Hz، فقط روی قاب‌های بلندتر از ۱٪ ِ قله؛ فقط برای مقایسه با گزارش‌های پیشین."""
    import numpy as np

    from instai.render import prosody

    data, sr = prosody.read_wav(path)
    hop = int(sr * 0.02)
    frames = [data[i:i + 2 * hop] for i in range(0, len(data) - 2 * hop, hop)]
    if not frames:
        return 0.0
    energy = np.array([float((f ** 2).mean()) for f in frames])
    voiced = [f for f, e in zip(frames, energy) if e > energy.max() * 0.01]
    hi = lo = 1e-12
    for f in voiced:
        spec = np.abs(np.fft.rfft(f * np.hanning(len(f)))) ** 2
        freqs = np.fft.rfftfreq(len(f), 1.0 / sr)
        hi += float(spec[freqs >= 3000].sum())
        lo += float(spec[(freqs >= 300) & (freqs < 3000)].sum())
    return round(10.0 * math.log10(hi / lo), 2)


def median_f0(path: Path, lo: float = 70.0, hi: float = 400.0) -> float | None:
    """زیروبمیِ میانه (هرتز) روی همهٔ قاب‌های واکدارِ ۴۰ms (خودهمبستگیِ هر قاب، فقط قاب‌های با همبستگیِ ≥ ۰٫۵ و انرژیِ کافی).

    `prosody.estimate_f0` فقط بلندترین تکه را می‌سنجد و روی خروجیِ واقعیِ MOSS تا ۳ نیم‌پرده خطا داشت (۱۲/۲۰)؛ این سنجه برای گزارشِ آزمون است."""
    import numpy as np

    from instai.render import prosody

    data, sr = prosody.read_wav(path)
    win, hop = int(sr * 0.04), int(sr * 0.01)
    if len(data) < win * 4:
        return None
    frames = np.stack([data[i:i + win] for i in range(0, len(data) - win, hop)])
    energy = (frames ** 2).mean(axis=1)
    gate = float(np.percentile(energy, 95)) * 10 ** (-25 / 10.0)
    lo_i, hi_i = int(sr / hi), int(sr / lo)
    f0 = []
    for fr, e in zip(frames, energy):
        if e < gate:
            continue
        fr = fr - fr.mean()
        ac = np.correlate(fr, fr, mode="full")[win - 1:]
        if ac[0] <= 0 or hi_i >= len(ac):
            continue
        lag = lo_i + int(np.argmax(ac[lo_i:hi_i]))
        if ac[lag] / ac[0] >= 0.5:
            f0.append(sr / lag)
    return round(float(np.median(f0)), 1) if len(f0) >= 5 else None


def measure(path: Path) -> dict:
    """اندازه‌های یک فایل: مدت، مدتِ گفتار (بی‌مکث)، زیروبمی، بلندی (RMS) و شیبِ طیفی."""
    from instai.render import prosody

    a = prosody.analyze(path)
    a["speech_sec"] = round(max(0.01, a["seconds"] - a["pause_sec"]), 3)
    a["tilt_db"] = spectral_tilt_db(path)
    a["narrow_tilt_db"] = narrow_tilt_db(path)
    a["f0_hz"] = median_f0(path) or a.get("f0_hz")          # ۱۲/۲۰: میانهٔ همهٔ قاب‌ها، نه فقط بلندترین تکه
    return a


def expected(plan) -> dict:
    """اندازهٔ اسمیِ هر محور از `TonePlan`: سرعتِ گفتار (٪)، زیروبمی (نیم‌پرده)، روشنی (dB، treble+presence−bass/2) و بلندی (dB)."""
    return {"rate_pct": round((plan.tempo - 1.0) * 100.0, 1), "pitch_st": round(plan.pitch_st, 2),
            "bright_db": round(plan.treble_db + 0.5 * plan.presence_db - 0.5 * plan.bass_db, 2), "loud_db": round(plan.gain_db, 2)}


def compare(got: dict, base: dict, exp: dict) -> dict:
    """هر محورِ ادعاشده را با خنثی مقایسه می‌کند: {محور: {expected, measured, ok}} و ok کلی."""
    checks = {}
    if abs(exp["rate_pct"]) >= MIN_CLAIM["rate_pct"]:
        m = (base["speech_sec"] / got["speech_sec"] - 1.0) * 100.0
        checks["rate"] = {"expected_pct": exp["rate_pct"], "measured_pct": round(m, 1), "ok": m * exp["rate_pct"] > 0 and abs(m) >= FRACTION * abs(exp["rate_pct"])}
    if abs(exp["pitch_st"]) >= MIN_CLAIM["pitch_st"] and got.get("f0_hz") and base.get("f0_hz"):
        m = 12.0 * math.log2(got["f0_hz"] / base["f0_hz"])
        checks["pitch"] = {"expected_st": exp["pitch_st"], "measured_st": round(m, 2), "ok": m * exp["pitch_st"] > 0 and abs(m) >= FRACTION * abs(exp["pitch_st"])}
    if abs(exp["bright_db"]) >= MIN_CLAIM["bright_db"]:
        m = got["tilt_db"] - base["tilt_db"]
        checks["bright"] = {"expected_db": exp["bright_db"], "measured_db": round(m, 2), "ok": m * exp["bright_db"] > 0,
                            "narrow_db": round(got["narrow_tilt_db"] - base["narrow_tilt_db"], 2)}
    if abs(exp["loud_db"]) >= MIN_CLAIM["loud_db"]:
        m = got["rms_db"] - base["rms_db"]
        checks["loud"] = {"expected_db": exp["loud_db"], "measured_db": round(m, 2), "ok": m * exp["loud_db"] > 0}
    return {"checks": checks, "ok": all(c["ok"] for c in checks.values()) if checks else True}


def neutral_base(takes: list[dict]) -> dict | None:
    """پایهٔ مقایسه: میانهٔ اندازه‌های همهٔ اجراهای خنثی (یک اجرای MOSS به‌تنهایی پراکنده است)؛ هیچ اجرا ⇐ None.

    The baseline: the median of every neutral take (a single MOSS take is noisy)."""
    from statistics import median

    if len(takes) < 2:
        return takes[0] if takes else None
    return {k: median(t[k] for t in takes if t.get(k) is not None) for k, v in takes[0].items() if isinstance(v, (int, float))}


def cmd_plan(args) -> None:
    """`plan.json` و نمونه‌های مرجعِ هر احساس (`clip-<احساس>.wav`) را در `--out` می‌سازد."""
    from instai.render import prosody
    from instai.voicetone import plan as tone_plan

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    emotions = [e.strip() for e in args.emotions.split(",") if e.strip()]
    levels = [float(x) for x in args.intensities.split(",") if x.strip()]
    rows = [{"key": "neutral", "id": "ia-neutral"}]
    rows += [{"key": "neutral", "id": f"ia-neutral#{n + 1}", "seed": args.seed + 97 * n} for n in range(1, max(1, args.neutral_takes))]      # پایه = میانهٔ این‌ها
    clips = {}
    for emo in emotions:
        clip = out / f"clip-{emo}.wav"
        clips[emo] = prosody.process(Path(args.ref), clip, _plan_for(emo, 1.0).post_dict())
        for lvl in levels:
            plan = _plan_for(emo, lvl)
            native, _, _ = tone_plan.split_for_engine("moss", plan)
            params = tone_plan.engine_params("moss", native)
            base = {"key": emo, "intensity": lvl, **params}
            rows.append({**base, "id": f"ia-{emo}@{lvl:g}"})
            rows.append({**base, "id": f"ia-{emo}@{lvl:g}+clip", "reference_file": clip.name})
    doc = {"engine": "moss", "product": "instai", "text": args.text, "voice": "mana", "seed": args.seed, "tones": rows,
           "clips": {k: v.get("applied") for k, v in clips.items()}}
    (out / "plan.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"plan written: {out / 'plan.json'} ({len(rows)} rows, {len(clips)} clips)")


def cmd_report(args) -> None:
    """فایل‌های برگشته را می‌سنجد، پس‌پردازشِ تولیدی را اعمال می‌کند و نتیجهٔ هر ردیف را (خام/نهایی/اثرِ نمونه) چاپ می‌کند."""
    from instai.render import prosody
    from instai.voicetone import plan as tone_plan

    folder = Path(args.dir)
    plan_doc = json.loads(Path(args.plan or folder / "plan.json").read_text(encoding="utf-8"))
    final_dir = folder / "final"
    final_dir.mkdir(exist_ok=True)
    raw, final, rows = {}, {}, {}
    for row in plan_doc["tones"]:
        wav = folder / f"{row['id']}.wav"
        if not wav.is_file():
            continue
        rows[row["id"]] = row
        raw[row["id"]] = measure(wav)
        if row["key"] == "neutral":
            final[row["id"]] = raw[row["id"]]
            continue
        tp = _plan_for(row["key"], float(row["intensity"]))
        _, post, _ = tone_plan.split_for_engine("moss", tp, ref_matched=bool(row.get("reference_file")))
        dst = final_dir / wav.name
        prosody.process(wav, dst, post, bright_level=tone_plan.bright_level("moss", plan_doc.get("text") or ""))
        final[row["id"]] = measure(dst)
    base = neutral_base([raw[rid] for rid, row in rows.items() if row["key"] == "neutral"])      # ردیفِ خنثی (id دلخواه، مثلاً ia2-neutral)
    result = {"product": "instai", "engine": "moss", "rows": {}, "ok": bool(base)}
    if not base:
        result["error"] = "neutral take missing"
    for rid, row in rows.items():
        if row["key"] == "neutral" or not base:
            continue
        exp = expected(_plan_for(row["key"], float(row["intensity"])))
        item = {"emotion": row["key"], "intensity": row["intensity"], "clip": bool(row.get("reference_file")), "expected": exp,
                "raw": compare(raw[rid], base, exp), "final": compare(final[rid], base, exp)}
        if row.get("reference_file") and rid.replace("+clip", "") in raw:
            item["clip_effect"] = compare(raw[rid], raw[rid.replace("+clip", "")], exp)      # آیا MOSS از خودِ نمونه پیروی می‌کند؟
        result["rows"][rid] = item
        result["ok"] = result["ok"] and item["final"]["ok"]
    result["measured"] = {"raw": raw, "final": final}
    text = json.dumps(result, ensure_ascii=False, indent=1)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    print(text)


def summarise(reports: list[dict]) -> dict:
    """چند گزارش (صدا/جمله/seedهای مختلف) ⇐ برای هر «احساس@شدت[+clip]» و هر محور: اسمی، میانه، کمینه، بیشینه، «چند از چند» و حکم روی میانه.

    Several reports -> per row and axis: nominal, median, min, max, passes and a verdict on the MEDIAN (one MOSS take alone is too noisy to judge)."""
    from statistics import median

    keys = {"rate": ("expected_pct", "measured_pct"), "pitch": ("expected_st", "measured_st"), "bright": ("expected_db", "measured_db"), "loud": ("expected_db", "measured_db")}
    got: dict = {}
    for rep in reports:
        for item in rep.get("rows", {}).values():
            rid = f"{item['emotion']}@{item['intensity']:g}" + ("+clip" if item["clip"] else "")
            for axis, c in item["final"]["checks"].items():
                exp, meas = keys[axis]
                a = got.setdefault(rid, {}).setdefault(axis, {"nominal": c[exp], "values": [], "passed": 0})
                a["values"].append(c[meas])
                a["passed"] += bool(c["ok"])
    rows = {}
    for rid, axes in sorted(got.items()):
        out = {}
        for axis, a in axes.items():
            mid = round(median(a["values"]), 2)
            out[axis] = {"nominal": a["nominal"], "median": mid, "min": min(a["values"]), "max": max(a["values"]), "passed": a["passed"], "takes": len(a["values"]),
                         "ok": mid * a["nominal"] > 0 and abs(mid) >= FRACTION * abs(a["nominal"])}
        rows[rid] = {"ok": all(x["ok"] for x in out.values()), "axes": out}
    return {"ok": bool(rows) and all(r["ok"] for r in rows.values()), "reports": len(reports), "rows": rows}


def cmd_summary(args) -> None:
    """گزارش‌های `--reports` را می‌خواند، یک‌جا می‌کند و چاپ/ذخیره می‌کند."""
    text = json.dumps(summarise([json.loads(Path(p).read_text(encoding="utf-8")) for p in args.reports]), ensure_ascii=False, indent=1)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    print(text)


def _setup() -> None:
    """جنگوی InstAI را (فقط برای تنظیم‌های مسیرِ ابزار مثلِ ffmpeg) آماده می‌کند؛ به پایگاهِ داده دست نمی‌زند."""
    import os

    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "instai.settings")
    import django

    django.setup()


def main() -> None:
    """نقطهٔ ورودیِ خط فرمان (`plan` / `report`)."""
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan")
    p.add_argument("--ref", required=True, help="wavِ صدای مرجعِ خنثی (همان که روی گره «mana» است)")
    p.add_argument("--out", required=True)
    p.add_argument("--emotions", default=DEFAULT_EMOTIONS)
    p.add_argument("--intensities", default=DEFAULT_INTENSITIES)
    p.add_argument("--text", default=DEFAULT_TEXT)
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--neutral-takes", type=int, default=1, help="چند اجرای خنثی با seedهای مختلف؛ گزارش با میانهٔ آن‌ها مقایسه می‌کند")
    p.set_defaults(fn=cmd_plan)
    r = sub.add_parser("report")
    r.add_argument("--dir", required=True)
    r.add_argument("--plan", default="")
    r.add_argument("--out", default="")
    r.set_defaults(fn=cmd_report)
    s = sub.add_parser("summary")
    s.add_argument("--reports", nargs="+", required=True)
    s.add_argument("--out", default="")
    s.set_defaults(fn=cmd_summary)
    args = ap.parse_args()
    _setup()
    args.fn(args)


if __name__ == "__main__":
    main()
