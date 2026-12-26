r"""سرورِ ACE-Step 1.5 (موسیقی) با همان پروتکلِ `/health` + `/run`: پشتِ آن یک API ِ ACE-Step (از پوشهٔ vendor) اجرا می‌شود؛ حالتِ `--fake` یک تُنِ ساختگی می‌دهد. `main()` خط فرمان را می‌خواند. برگرفته از Qasem.

Adapted from Qasem: processing-server/audio/acestep_server.py (same /health + /run protocol as the NMarketing agent).
InstAI runs these from its own folder: `--home` is the InstAI root (models/ and vendor/ live there).

Background music: ACE-Step 1.5 (MIT; its output may be used commercially) through its own REST API.

Run by agent.py inside venvs\acestep (Download-Models.bat makes it):

    venvs\acestep\Scripts\python.exe audio\acestep_server.py --port 5642

This only prepares ACE-Step's own API server (acestep/api_server.py, as its start_api_server.bat does) for this
node: the checkpoints downloaded into models\acestep\checkpoints, no 5Hz language model (instrumental beds do
not need it and it would take 4 GB more of VRAM), no flash-attention (no Windows wheel for Python 3.12), no
automatic downloads, and the models load at start-up so an open port means "ready". The agent then speaks the
documented API: POST /release_task, POST /query_result, GET /v1/audio?path=..., GET /health.
The process exits with the agent (--parent-pid), like the other GPU workers.
"""
import argparse
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import parent_alive  # noqa: E402

#: the checkpoint folders this server really loads (no 5 Hz LM: ACESTEP_INIT_LLM=false)
NEEDED_PARTS = ("acestep-v15-turbo", "vae", "Qwen3-Embedding-0.6B")
#: exit code «models incomplete - download them outside the job»
EXIT_MODELS_INCOMPLETE = 3
WEIGHT_FILES = ("model.safetensors", "model.safetensors.index.json", "pytorch_model.bin", "pytorch_model.bin.index.json",
                "diffusion_pytorch_model.safetensors")


# ACE-Step's API always reads its checkpoints from <repo>/checkpoints (its own fixed project_root), whatever ACESTEP_PROJECT_ROOT says, while
# Download-Models puts them in models/acestep/checkpoints. Without the helpers below it downloads the whole model again inside a music job
# (from NMarketing:processing/audio/acestep_server.py).

def has_weights(folder):
    """آیا این پوشهٔ چک‌پوینت دست‌کم یک فایلِ وزن دارد (همان قاعدهٔ خودِ ACE-Step)؟ ورودی: مسیر؛ خروجی: bool."""
    return any(os.path.isfile(os.path.join(folder, f)) for f in WEIGHT_FILES)


def missing_parts(checkpoints):
    """کدام بخش‌های لازم (NEEDED_PARTS) وزن ندارند. ورودی: پوشهٔ checkpoints؛ خروجی: list[str]."""
    return [p for p in NEEDED_PARTS if not has_weights(os.path.join(checkpoints, p))]


def _link_dir(link, target):
    """پوشهٔ link را پیوندی به target می‌سازد (ویندوز: junction بی‌نیاز به مدیر؛ جاهای دیگر symlink). خروجی: bool موفقیت."""
    try:
        if sys.platform.startswith("win"):
            import subprocess

            r = subprocess.run(["cmd", "/d", "/c", "mklink", "/J", link, target], capture_output=True, timeout=30)
            return r.returncode == 0 and os.path.isdir(link)
        os.symlink(target, link, target_is_directory=True)
        return True
    except Exception:  # noqa: BLE001
        return False


def link_checkpoints(repo, root):
    """API ِ ACE-Step چک‌پوینت‌ها را همیشه از <repo>\\checkpoints می‌خواند (project_root ِ ثابتِ خودش)، ولی دانلودِ InstAI آن‌ها را در
    models\\acestep\\checkpoints می‌گذارد. این‌جا بخش‌های لازمی که در repo وزن ندارد ولی در models کامل است با پیوند در دسترس
    می‌شوند (نبودِ کلِ پوشه ⇒ یک پیوند به کلِ پوشه). پوشهٔ بی‌وزن (دانلودِ نیمه‌کارهٔ خودِ ACE-Step) هرگز پاک نمی‌شود: با پسوندِ
    «.incomplete-<زمان>» کنار می‌رود؛ پیوندِ شکسته فقط خودِ پیوند برداشته می‌شود.

    ورودی: repo (vendor\\ACE-Step-1.5)، root (models\\acestep)؛ خروجی: مسیرِ checkpoints ِ مؤثر (همان که ACE-Step می‌خواند).
    """
    eff = os.path.join(repo, "checkpoints")
    ours = os.path.join(root, "checkpoints")
    if not os.path.isdir(ours) or os.path.normcase(os.path.abspath(eff)) == os.path.normcase(os.path.abspath(ours)):
        return eff
    if not os.path.exists(eff):
        if _link_dir(eff, ours):
            print("[acestep] linked %s -> %s" % (eff, ours), flush=True)
        return eff
    for part in missing_parts(eff):
        src = os.path.join(ours, part)
        dst = os.path.join(eff, part)
        if not has_weights(src):
            continue
        if os.path.lexists(dst) and not os.path.exists(dst):
            try:                                  # a broken link/junction: only the link itself goes (rmdir = junction on Windows)
                os.rmdir(dst)
            except OSError:
                try:
                    os.unlink(dst)
                except OSError:
                    continue
        elif os.path.exists(dst):
            # a folder without weights = ACE-Step's own interrupted download (seen in NMarketing: it re-fetched the whole main model
            # inside a customer job). It is moved aside, never deleted, and the complete copy is linked in its place.
            aside = "%s.incomplete-%s" % (dst, time.strftime("%Y%m%d%H%M%S"))
            try:
                os.rename(dst, aside)
                print("[acestep] %s had no weights - moved aside to %s" % (dst, aside), flush=True)
            except OSError as e:
                print("[acestep] could not move %s aside (%s)" % (dst, e), flush=True)
                continue
        if _link_dir(dst, src):
            print("[acestep] linked %s -> %s" % (dst, src), flush=True)
    return eff


def refuse_download(what):
    """دانلود داخلِ کارِ مشتری ممنوع: خطِ MODELS_INCOMPLETE را چاپ و فرایند را با کدِ ۳ می‌بندد (دانلود کارِ Download-Models است، نه کارِ مشتری). ورودی: what (نامِ مدل)؛ اثر: os._exit."""
    print("MODELS_INCOMPLETE: ACE-Step wanted to download '%s' inside a job - refused; download the models "
          "outside jobs (Download-Models.bat --only acestep)" % what, flush=True)
    os._exit(EXIT_MODELS_INCOMPLETE)


def narrow_model_checks(checkpoints):
    """بررسیِ «مدلِ اصلی» ِ ACE-Step را به سه بخشی که واقعاً بار می‌شوند محدود و هر دانلودِ خودکارش را ممنوع می‌کند
    (INSTAI_ACESTEP_ALLOW_DOWNLOAD=1 ⇒ دست نمی‌زند). باید پیش از import ِ acestep.api_server صدا زده شود.

    ورودی: checkpoints؛ خروجی: list نامِ تابع‌هایی که وصله شدند (برای لاگ/آزمون). نسخهٔ دیگری از ACE-Step ⇒ بی‌صدا هیچ.
    """
    if os.environ.get("INSTAI_ACESTEP_ALLOW_DOWNLOAD") == "1":
        return []
    patched = []
    try:
        import acestep.model_downloader as md
    except Exception as e:  # noqa: BLE001 - another ACE-Step layout: leave it alone
        print("[acestep] note: model checks not narrowed (%s)" % e, flush=True)
        return patched

    def main_ok(checkpoints_dir=None, *a, **k):
        """«مدلِ اصلی هست؟» فقط برای سه بخشِ لازم (نه LM ِ ۴ گیگابایتی)."""
        return not missing_parts(str(checkpoints_dir or checkpoints))

    md.check_main_model_exists = main_ok
    patched.append("check_main_model_exists")
    for name in ("download_main_model", "download_submodel", "download_model", "ensure_lm_model"):
        if hasattr(md, name):
            setattr(md, name, lambda *a, _n=name, **k: refuse_download(_n))
            patched.append(name)
    try:
        import acestep.api.model_download as amd

        real = amd.ensure_model_downloaded

        def ensure_present(model_name, checkpoint_dir, *a, **k):
            """مدل باید از پیش باشد؛ نبود ⇒ refuse_download (هیچ دانلودی داخلِ کار)."""
            if has_weights(os.path.join(str(checkpoint_dir), str(model_name))):
                return real(model_name, checkpoint_dir, *a, **k)
            refuse_download(model_name)

        amd.ensure_model_downloaded = ensure_present
        patched.append("ensure_model_downloaded")
    except Exception:  # noqa: BLE001 - older layouts have no acestep.api.model_download
        pass
    return patched




def run_fake(port, parent_pid):
    """پروتکلِ REST ِ ACE-Step (release_task / query_result / v1/audio / health) را با یک صدای آزمونی جواب می‌دهد.

    ACE-Step's REST protocol (release_task / query_result / v1/audio / health) answered with a test tone: tests and smoke checks."""
    import json
    import tempfile
    import uuid
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from urllib.parse import parse_qs, urlparse

    from _common import fake_tone, write_wav

    tasks = {}
    tmp = tempfile.mkdtemp(prefix="acestep-fake-")

    class H(BaseHTTPRequestHandler):
        """کنترل‌کنندهٔ HTTPِ حالتِ ساختگی."""

        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            """لاگ را خاموش می‌کند."""
            pass

        def _json(self, obj, code=200):
            """پاسخِ JSON با کد."""
            body = json.dumps(obj).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            """`/health` و مسیرهای فایلِ خروجی را پاسخ می‌دهد."""
            u = urlparse(self.path)
            if u.path == "/health":
                return self._json({"data": {"status": "ok"}, "code": 200})
            if u.path == "/v1/audio":
                path = parse_qs(u.query).get("path", [""])[0]
                if not path.startswith(tmp) or not os.path.isfile(path):
                    return self._json({"error": "not found"}, 404)
                data = open(path, "rb").read()
                self.send_response(200)
                self.send_header("Content-Type", "audio/wav")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                return self.wfile.write(data)
            return self._json({"error": "unknown path"}, 404)

        def do_POST(self):
            """`/run` را با تُنِ ساختگی پاسخ می‌دهد."""
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n).decode("utf-8") or "{}")
            u = urlparse(self.path)
            if u.path == "/release_task":
                tid = uuid.uuid4().hex
                secs = float(body.get("audio_duration") or 10)
                out = os.path.join(tmp, tid + ".wav")
                write_wav(out, fake_tone(min(secs, 20.0), 24000, 330.0), 24000)
                tasks[tid] = {"file": "/v1/audio?path=" + out, "duration": secs}
                return self._json({"data": {"task_id": tid}, "code": 200})
            if u.path == "/query_result":
                rows = []
                for tid in body.get("task_id_list", []):
                    t = tasks.get(tid)
                    rows.append({"task_id": tid, "status": 1 if t else 2,
                                 "result": json.dumps([{"file": t["file"], "metas": {"duration": t["duration"], "bpm": 100}}]) if t else "unknown task"})
                return self._json({"data": rows, "code": 200})
            return self._json({"error": "unknown path"}, 404)

    server = ThreadingHTTPServer(("127.0.0.1", port), H)
    if parent_pid:
        def watchdog():
            """با مرگِ والد سرور را می‌بندد."""
            while True:
                time.sleep(5)
                if not parent_alive(parent_pid):
                    os._exit(0)
        threading.Thread(target=watchdog, daemon=True).start()
    print("[acestep] fake REST server on http://127.0.0.1:%d" % port, flush=True)
    server.serve_forever()


def main():
    """آرگومان‌ها را می‌خواند و سرورِ ACE-Step (یا حالتِ ساختگی) را راه می‌اندازد."""
    ap = argparse.ArgumentParser(description="InstAI: ACE-Step 1.5 API server")
    ap.add_argument("--port", type=int, default=5642)
    ap.add_argument("--home", default=os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    ap.add_argument("--models-dir", default="", help="folder with acestep/checkpoints (e.g. NMarketing's, found by model discovery)")
    ap.add_argument("--vendor-dir", default="", help="folder with ACE-Step-1.5/")
    ap.add_argument("--work-dir", default="", help="scratch folder for tmp/ and cache/ (InstAI's data folder; never another product's)")
    ap.add_argument("--fake", action="store_true", help="no models: speak ACE-Step's REST protocol with a test tone (tests)")
    ap.add_argument("--parent-pid", type=int, default=0)
    args = ap.parse_args()
    if args.fake:
        return run_fake(args.port, args.parent_pid)
    repo = os.path.join(args.vendor_dir or os.path.join(args.home, "vendor"), "ACE-Step-1.5")
    root = os.path.join(args.models_dir or os.path.join(args.home, "models"), "acestep")
    work = args.work_dir or root
    if not os.path.exists(os.path.join(repo, "acestep", "api_server.py")):
        print("missing %s - run Download-Models.bat" % os.path.join(repo, "acestep", "api_server.py"), flush=True)
        sys.exit(2)
    checkpoints = os.path.join(root, "checkpoints")
    # links are written only into InstAI's own vendor folder; another product's vendor folder (found by discovery) is never changed
    if os.path.normcase(os.path.abspath(repo)).startswith(os.path.normcase(os.path.abspath(args.home)) + os.sep):
        checkpoints = link_checkpoints(repo, root)
    elif not missing_parts(os.path.join(repo, "checkpoints")):
        checkpoints = os.path.join(repo, "checkpoints")
    gone = missing_parts(checkpoints)
    if gone:
        print("missing %s - run Download-Models.bat" % ", ".join(os.path.join(checkpoints, g) for g in gone), flush=True)
        sys.exit(EXIT_MODELS_INCOMPLETE)
    os.environ.setdefault("ACESTEP_CHECKPOINTS_DIR", checkpoints)       # the same folder for ACE-Step's orchestrator
    env = {
        "ACESTEP_PROJECT_ROOT": root,            # checkpoints\ lives here (only read)
        "ACESTEP_CONFIG_PATH": "acestep-v15-turbo",
        "ACESTEP_INIT_LLM": "false",
        "ACESTEP_USE_FLASH_ATTENTION": "false",
        "ACESTEP_NO_INIT": "false",              # load at start-up: an open port means ready
        "ACESTEP_DOWNLOAD_SOURCE": "huggingface",
        "ACESTEP_TMPDIR": os.path.join(work, "tmp"),
        "TRITON_CACHE_DIR": os.path.join(work, "cache", "triton"),
        "TORCHINDUCTOR_CACHE_DIR": os.path.join(work, "cache", "inductor"),
        "TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD": "1",
    }
    for k, v in env.items():
        os.environ.setdefault(k, v)
    os.makedirs(os.environ["ACESTEP_TMPDIR"], exist_ok=True)
    os.chdir(root)
    sys.path.insert(0, repo)
    if args.parent_pid:
        def watchdog():
            """با مرگِ والد سرور را می‌بندد."""
            while True:
                time.sleep(5)
                if not parent_alive(args.parent_pid):
                    print("[acestep] the agent is gone - exiting to free the GPU", flush=True)
                    os._exit(0)
        threading.Thread(target=watchdog, daemon=True).start()
    patched = narrow_model_checks(checkpoints)                      # before the import below
    if patched:
        print("[acestep] no downloads inside jobs (%s)" % ", ".join(patched), flush=True)
    from acestep.api_server import main as api_main

    sys.argv = ["acestep-api", "--host", "127.0.0.1", "--port", str(args.port)]
    api_main()


if __name__ == "__main__":
    main()
