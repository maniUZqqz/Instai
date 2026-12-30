"""کارگرِ شنیدن (تشخیصِ گفتار) برای «گوشِ گوینده»: مدل را یک بار بار می‌کند و به هر خطِ ورودی یک پاسخ می‌دهد. در محیطِ پایتونِ faster-whisper اجرا می‌شود، نه محیطِ InstAI.

همان کارگرِ `NMarketing:processing/pron_asr_worker.py --serve`. پروتکل: خطِ «READY …»، بعد برای هر `{"file", "language"}` یک خطِ «HEARD {json}».
`--file ضبط --out words.json`: یک ضبطِ بلند را با زمانِ هر واژه می‌نویسد و تمام می‌شود (کارِ «voice.hear»، صفحهٔ «تغییرِ صدا»).
The listening worker (speech recognition) of `voicetone/ear.py`; runs in the faster-whisper environment, one JSON line in, one "HEARD {json}" line out."""
import argparse
import json
import os
import sys
import time


def add_cuda_dlls():
    """Put <site-packages>/nvidia/*/bin on the DLL search path (Windows) and on PATH."""
    added = []
    for base in sys.path:
        root = os.path.join(base, "nvidia")
        if not os.path.isdir(root):
            continue
        for name in sorted(os.listdir(root)):
            for sub in ("bin", "lib"):
                d = os.path.join(root, name, sub)
                if os.path.isdir(d):
                    added.append(d)
                    if hasattr(os, "add_dll_directory"):
                        try:
                            os.add_dll_directory(d)
                        except OSError:
                            pass
    if added:
        os.environ["PATH"] = os.pathsep.join(added + [os.environ.get("PATH", "")])
    return added


def load(model_dir, cpu_model_dir, device="auto", ctypes=("float16", "int8_float16")):
    """بارگذاری (متدِ «load»)

    ورودی: model_dir, cpu_model_dir, device='auto'؛ خروجی: tuple(5).
    """
    from faster_whisper import WhisperModel
    import ctranslate2

    add_cuda_dlls()
    reason = ""
    if device in ("auto", "cuda") and ctranslate2.get_cuda_device_count() > 0:
        for ctype in ctypes:
            try:
                return WhisperModel(model_dir, device="cuda", compute_type=ctype), "cuda", ctype, "", model_dir
            except Exception as e:  # noqa: BLE001
                reason = "CUDA could not be used: %s" % str(e)[:200]
    elif device == "auto":
        reason = "CTranslate2 sees no CUDA device"
    use = cpu_model_dir or model_dir
    return WhisperModel(use, device="cpu", compute_type="int8", cpu_threads=4), "cpu", "int8", reason, use


def serve(model, language):
    """گوشِ ماندگار (hear.Ear): هر خطِ ورودی یک فایل {"file", "language"} است و جوابش یک خط «HEARD {json}»؛ پایانِ ورودی ⇒ پایان.

    One JSON line in, one "HEARD {json}" line out, the model stays loaded between sentences."""
    for line in sys.stdin:
        try:
            row = json.loads(line)
            timed = {"word_timestamps": True} if row.get("words") else {"without_timestamps": True}
            segments, info = model.transcribe(row["file"], language=row.get("language") or language or None, beam_size=5, vad_filter=False,
                                              condition_on_previous_text=False, **timed)
            segments = list(segments)
            out = {"text": " ".join(s.text.strip() for s in segments).strip(), "duration": round(info.duration, 2)}
            if row.get("words"):                       # زمانِ هر واژه، برای زیرنویس (hear.Ear.clock)
                out["words"] = [{"w": w.word.strip(), "s": round(w.start, 2), "e": round(w.end, 2)} for s in segments for w in s.words or () if w.word.strip()]
        except Exception as e:  # noqa: BLE001 - one bad file must not end the service
            out = {"text": "", "error": str(e)[:200]}
        print("HEARD " + json.dumps(out), flush=True)


def words_of(model, path, language, out):
    """یک ضبط ⇐ `words.json`: {language, duration, words: [{w, s, e}]}؛ تکه به تکه شنیده می‌شود تا جملهٔ آرام جا نیفتد (`asr_pieces.py`).

    One recording with the time of every word, heard piece by piece, so that no quiet sentence is skipped."""
    import asr_pieces

    rows, language, _sure, seconds = asr_pieces.listen(model, path, language or None)
    words = [{"w": w["word"].strip(), "s": w["start"], "e": w["end"]} for row in rows for w in row.get("words", ()) if w["word"].strip()]
    with open(out, "w", encoding="utf-8") as f:
        json.dump({"language": language, "duration": seconds, "words": words}, f, ensure_ascii=False)


def main(argv=None):
    """مدل را بار می‌کند، READY می‌گوید و تا پایانِ ورودی گوش می‌دهد؛ با `--file` فقط همان یک ضبط را می‌نویسد. Load, say READY, serve until stdin ends, or one file."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--serve", action="store_true")
    ap.add_argument("--file", default="")
    ap.add_argument("--out", default="")
    ap.add_argument("--model-dir", required=True)
    ap.add_argument("--language", default="fa")
    ap.add_argument("--device", default="auto")
    a = ap.parse_args(argv)
    t0 = time.time()
    model, device, compute, _reason, _used = load(a.model_dir, None, a.device, ctypes=("int8_float16", "float16"))
    print("READY %s %s %.1fs" % (device, compute, time.time() - t0), flush=True)
    if a.file:
        words_of(model, a.file, a.language, a.out)
    else:
        serve(model, a.language)
    return 0


if __name__ == "__main__":
    sys.exit(main())
