# InstAI - working rules

Full product and engineering brief: `docs/BRIEF.md` (read it first in every new session).
Developer docs in Persian (architecture, every file, where to change what): `docs/ARCHITECTURE-fa.md`, `docs/FILES-fa.md`, `docs/DOCS-PROGRESS.md`; every file and function carries a Persian comment. After adding a file run `python scripts/gen_files_doc.py`; comment-only changes are proven with `python scripts/check_comments_only.py`.
Decisions made so far: `docs/DECISIONS.md`. Measured numbers: `docs/BENCHMARKS.md`. Models and licences: `docs/MODELS.md`.

## Working with the owner (brief section 0)
- The owner reads **Persian only**. Every report, question and summary to him is plain Persian: short, facts and numbers, no jargon.
  Code, identifiers and commit messages stay in English.
- He is not a command-line user. Anything he must run is a double-click `.bat` file or a button in the UI.
  Never tell him to type a command with flags. Console text inside `.bat` files is **English/ASCII** (the Windows console garbles Persian).
- Work in phases (brief section 11). Each phase ends with: a running app, green tests, a commit/push to `main`,
  and a Persian report (what works, what was measured, what is not done, what he must decide).
- Ask him only what is truly his decision: content, taste, money, accounts, licences. Decide engineering questions
  yourself and write them in `docs/DECISIONS.md`, one line each, with the reason.
- Never claim quality or speed that was not measured on his hardware. Measured numbers go to `docs/BENCHMARKS.md`.

## Engineering rules (brief section 12)
- Tests for every service: unit tests, an end-to-end pipeline test with **fake providers** (runs without a GPU),
  Playwright checks of the main screens, and a GPU smoke test that runs only on the real machine (`pytest -m gpu`).
- Structured logs, health checks, migrations, `.env.example`. No secrets, no models, no user data in git.
- Idempotent jobs and resumable downloads. Never delete user files; move them aside instead.
- Keep the app usable while a long render runs. Realistic ETAs come from measured runs.
- Small, readable modules. Comments only where the reason is not obvious.
- Commit after every working step. Push to `main` at the end of each phase.

## Project rules
- InstAI is a **separate product** from NMarketing (repo `Qasem`). Never modify Qasem, never import it at runtime;
  code adapted from it carries a one-line `Adapted from Qasem: <path>` note.
- Python 3.10-3.13 compatible (no `datetime.UTC`, `tomllib`, `StrEnum`, `typing.Self`).
- Everything must be testable with the **fake** providers; hardware/model detection degrades to "not found".
- The project is local-only (single user, no server); the one exception is the opt-in light server mode (section "Server (light) mode" below: web only, nothing generated, behind a login). Never put API keys in code or logs; they live in `.env`.
- Built UI is committed in `instai/static/app/`; sources in `frontend/`. Feature workstreams do NOT commit the built UI (it is rebuilt once at the end).

## The studio workflow (read `docs/STUDIO_PIPELINE.md`)
- Series go through a **development room** (template steps -> bible -> composition -> approval) and episodes through **pre-production** (script, storyboard, animatic, design, casting, gate) before production; gates follow the page's automation level.
- Apps: `instai/styles` (style & theme library), `instai/studio` (templates, boards, research docs, bible, design sheets, retakes, animatic, jobs), `instai/research_series.py` (real-series lookup), `instai/agents/llm.py` (text model per page and task).
- **Every UI text exists in Persian and English**: `frontend/src/i18n/fa.ts`, `en.ts` and `packs/*.ts`; `tests/test_i18n.py` enforces it. Never put a studio, franchise, artist or character name in a style prompt.
- A new job kind needs a `job.kind.<kind>` title in both languages; a new API error with a specific English text passes `message_en`.

## Handy commands (developer only)
- Tests: `.venv\Scripts\python -m pytest -q` (GPU/Playwright/slow markers: see `pytest.ini`).
- UI build: `cd frontend && npm install && npm run build` (writes to `instai/static/app/`).

## Model discovery (Models page)
- Never ask the owner for paths: `instai/core/discovery.py` finds ComfyUI / NMarketing voice engines / Piper / Ollama; `core/model_status.py` is the registry, the Models page payload and the offers. Use `runtime.comfyui_dir()`, `services.paths(key)`, `runtime.find_tool("piper")`; never hard-code a folder.
- Tests: `INSTAI_SCAN_DEFAULTS=0` (root conftest) keeps discovery off the real disk; give fake trees via `INSTAI_SCAN_ROOTS` or the `model_paths` setting (see tests/test_discovery.py).
- Optional downloads are `offer` blocks in `manifests/*.json`; they are fetched only after `confirm: true` from the UI. Pin a commit and sha256 for every new file.

## GPU use, model tests, queue status (2026-11-02; reasons in `docs/DECISIONS.md`)
- The owner saw Task Manager's GPU idle. ComfyUI is started only by `providers/comfy/launcher.py` (the .bat's own python, never `--cpu`, clean env) and `ensure_running` refuses a ComfyUI that works on the CPU; the default Ollama model is chosen by fit to the VRAM (`providers/ollama_fit.py`), never `names[0]`.
- Ollama is called streamed (`providers/ollama.py`): limit SILENCE, not total time; errors carry a Persian first line (`ProviderError.fa`). Do not go back to one fixed read timeout.
- A handler/provider reports what it is doing with `JobContext.live()` (or `jobs.context.report_live`); `jobs/describe.py` turns it into the queue text. Add a `KIND_TEXT` entry (fa + en) for every new job kind.
- Diagnostics: `core/gpu_diag.py` (+ `scripts/gpu_verdict.py` for `Test-GPU.bat`); model tests: `core/model_tests.py` (job kind `models.test`). New GPU-using code must go through `gpu/compute.run_task` so these checks apply.

## Phase 3/4 notes
- Two-PC design (worker agent, LAN gate, GPU task router): `docs/DECISIONS.md` section "Phase 3 / 4". PC B runs `START-WORKER.bat`; only `/api/worker/*` is ever exposed to the LAN.
- GPU work goes through `instai/gpu/compute.py` (`run_task` / `fan_out`), never straight to ComfyUI, so a worker PC can take it.
- The UI area for this work is the "Production lab" (`/lab`, `frontend/src/lab/`, own i18n namespace). Do not commit the built UI (`instai/static/app`) from worker sessions; the lead builds it.
- Never auto-publish: automatic posting needs per-page enablement + the adapter flag + every requirement (`publishing/adapters.can_auto_publish`).

## Platform: durable queue, computers report, scheduled downloads, version (0.6.0; audit in `docs/PLATFORM_AUDIT_fa.md`)
- **Waiting is not failing.** A `ProviderError` whose `wait` / `code` is in `jobs/queue.WAIT_CODES` (`worker_offline`, `worker_lost`, `ollama_down`, `comfy_down`, `gpu_busy`) makes `worker.execute` call `queue.defer`: the job goes back to `queued` with a Persian reason, the attempt is given back, no maximum wait (optional `ops_config.max_wait_hours`). Only a real error (after `max_attempts`) or Cancel ends a job. A new "service is not there" error must set `ProviderError(..., wait="...")` or use one of those codes; a handler may also raise `JobDeferred`.
- A dead worker process re-queues its jobs without an attempt (`reap_expired`, up to `MAX_LOST_FREE`). `compute.run_task` raises `worker_offline` when a paired PC that could do the task is offline; a worker that vanished mid-task is `RemoteTask.error_code = "worker_lost"`.
- Short queue writes are `@retry_on_lock` (`core/dbretry.py`); the worker API answers 503 + Retry-After on a stuck lock. Never retry inside `atomic()`.
- Downloads: `ops/downloads.py` (`start_packages`, `start_ollama`, `reschedule`), clock rules in `jobs/schedule.py` (local time of the PC; a window may pass midnight). A job with `Job.window` is claimed only inside it and `JobContext.check()` stops it (`JobDeferred`, no attempt) when the window closes. Every new download goes through these, never straight to `download_models.py`. Targets: this PC or a paired PC (`download.pack` task; needs the `downloads` capability).
- Report data: `ops/report.py` (`record_heartbeat` from this PC's worker and from `/api/worker/hello`, `maintain`, `explain` for plain-language errors); `Job.node/devices` say which computer did the GPU work. A new error kind worth explaining: add a rule to `EXPLAIN_RULES` (fa + en).
- **Version:** edit `VERSION` and add the newest entry (fa + en) to `CHANGELOG.json` together (`tests/test_platform_version.py` checks they agree). The badge is in `App.tsx` outside `<Routes>`; every .bat window reads `VERSION`.
- New screens use the `ops.*` keys in `frontend/src/i18n/packs/ops.ts`; server-sent texts come as `*_fa` / `*_en` pairs and the UI picks one.

## 0.10.0: update, Remotion, curated models, GPU first (reasons in `docs/DECISIONS.md`)
- **START.bat / START-WORKER.bat call `scripts/self_update.py` first** (exit code 10 = a start script itself changed: the one-line re-run trick; do not split that line). Protected folders live in `PROTECTED` there; never ship user data in the repo. A new top-level folder that belongs to the owner's PC must be added to `PROTECTED`.
- **Curated model library**: `manifests/curated.json` is generated (`scripts/gen_curated_manifest.py`); `ops/downloads.curated()` feeds the Downloads page; non-commercial / unclear licences need `confirm_licence`. `tests/test_curated.py` lists the owner's brief item by item.
- **Remotion**: `remotion/` (compositions + `render.mjs`), `instai/remotion/` (kit, toolchain, API), `instai/jobs/handlers/remotion.py` (`remotion.setup`, `remotion.render`), `scripts/setup_remotion.py` (automatic Node.js / npm / browser), page `frontend/src/remotion/`. A style vocabulary change in `instai/styles/schema.py` (animations, families) needs the matching entry in `remotion/src/kit/motion.ts` / `Stage.tsx` (a test checks). Never write a Remotion colour without `readableOn` / `accentOn` against its own surface. `render.mjs` events are lines starting `INSTAI_REMOTION `.
- **GPU / neighbours**: `gpu/ollama_tune.py` (plan + Ollama env), `gpu/coexist.py` (neighbours, ports, VRAM report, `release_idle`), `docs/COEXISTENCE.md`. New GPU-using code still goes through `gpu/compute.run_task`.
- **Gotcha when editing with a script**: a heredoc that holds Python source with backslashes can silently turn `
` into a real newline; write such files with a file tool, not a shell heredoc.
- UI QA: `python -m pytest tests_ui/test_qa_sweep.py` (see its docstring); the built UI is rebuilt by the lead, `tests/test_platform_version.py` fails until it is.
## Review fixes (0.11.0; reasons in `docs/DECISIONS.md`, "Review fixes")
- **A service that is not there yet is a WAIT**: use `compute.require_workflow(wid)` (never a non-retryable `not_ready`) before a ComfyUI graph; `ProviderError(wait=...)` / the `WAIT_CODES` do the rest.
- **Ladder snapshots must be JSON**: anything a new `live_*` returns goes through `ladder_bridge.json_safe` (done in `live()` and `_add_version`); a new bridged stage needs a test that reads the ladder with that content present.
- **Self-test GPU checks** are due one by one (`selftest.gpu_due`); add a new GPU check to `CHECKS` and to `_READY` (its own requirement). `gpu_stamp` is "every GPU check ran".
- **Optional downloads the brief depends on** may be listed in `ops/auto_offers.AUTO` (night window, disk margin, cancel = no); a manifest `dest` is checked by `tests/test_auto_offers.py` (backslashes doubled in JSON, never a lone `\t` or `\v`).
- **Persian screens never print a server key**: `word(lang, key)` in `pipeline/kit.tsx` (+ `tests/test_ui_words.py`) or an i18n key (`mdl.use.<workflow>`, enums in `tests/test_i18n.py`).
## Style library v2 and the idea bank (0.7.0; docs in `docs/STYLE_LIBRARY.md`, `docs/IDEA_BANK.md`)
- The MAIN library is the art/animation styles (`styles/builtin_styles.py` + `styles_more.py`, 8 groups, `suitability`, `gen` hints); the old "theme" is called **Color theme** / «تمِ رنگی» in every UI text (the API keeps `theme`). A new style = one `mk(...)` row + search names in `aliases.py`; **never** put a studio, brand or creator name in a style's name, description, tags or prompt (aliases are search-only; `aliases.KNOWN_AS` is a display-only "inspired by" caption for the names on the owner's list). Real sample pictures use one fixed neutral subject (`previews.SUBJECT`) and are queued by themselves in small chunks once ComfyUI is ready (`previews.auto_queue`).
- Generation code takes the look from `styles.library.compose_for_episode / compose_for_series / look_of` (series pick over page look), never from the page profile directly. New generation paths must do the same and put the look in their staleness hash.
- Ideas: `instai/ideabank` (seeds in `seeds_*.py`, no invented statistics, made-up people only; both languages for every field). A new job kind still needs `KIND_TEXT` + `job.kind.<kind>` in both languages.

## Studio ladder, identity, choice stories, channels (0.8.0; docs: `STUDIO_PIPELINE.md` section 9, `CONSISTENCY.md`, `CHOICE_STORIES.md`, `MINISERIES.md`, `selftests/studio-pipeline.md`)
- **Ladder** (`studio/ladder*.py`): 21 stages, each versioned (`StageDoc` / `StageVersion`), approved only when its `needs` are approved, **staleness is computed** (never stored). A new stage = one row in `ladder_stages.STAGES` (+ a role in `agents/pipeline_roles.py` and its fake in `pipeline_fake.py`, or a `derive_*` / `live_*` in `ladder_bridge.py`). Bridged stages are snapshotted, never edited in the ladder.
- **Identity** (`instai/identity`): a locked `CharacterLock` is read by `hero.keyframe_inputs` (-> `identity.service.plan_for_shot`) for EVERY technique; stick characters are drawn by `identity.stickshots` (no image model). The keyframe hash includes the lock versions. Never put a studio, brand or creator name in an anchor.
- **Stick kit** (`render/stick`): original characters from `spec.py` data; Persian text only through `render/fa_text.py` (never `ImageDraw.text` with Persian directly: Windows Pillow may lack fribidi).
- **Choice stories** (`instai/choice`): captions carry `{go:<id>}`, never post numbers; numbers come from `graph.renumber` (depth order). Only `services.save_graph` writes a graph.
- **Channel** (`instai/channel`): conventions are FORMAT/LENGTH/PACING/HOOKS only, never another channel's content; `services.write_episodes` is the only place a slate becomes episodes.
- New job kinds (`studio.ladder`, `identity.anchor`, `identity.sheets`, `choice.*`, `channel.season`) register their `KIND_TEXT` themselves and have `job.kind.*` keys in `i18n/packs/pipeline.ts`. The new screens (`frontend/src/pipeline/`) carry Persian/English pairs inline through `usePL()`.
- **Ready-made content** (0.9.0): `choice/story_templates.py` and `channel/season_templates.py` are plain data (cast of stick specs + posts / episodes) used by "Start with this story / season", by the planners' no-model fallback and by the self-test; `identity/cast.ensure_cast` makes their characters. A new template = one dict in the list + it must pass `tests/test_story_templates.py` (no warnings; never a studio, brand or creator name except the owner's own product, only published facts for it).
- **Self-test** (`studio/selftest.py`): one function per check returning `{verdict, reason_fa, reason_en, metrics}`; add a row to `CHECKS`. GPU checks must `skip` (not fail) when a model is missing. The job kind `studio.selftest` has `job.kind.studio.selftest` in `i18n/packs/pipeline.ts`.

## Autostart (0.12.0)
- `scripts/autostart.py` (stdlib; `--ensure` from START.bat step 2c, `--on`, `--off`, `--status`) keeps ONE Startup-folder shortcut to `scripts/START-AUTO.bat` in the current user's folder; off switches: `data\autostart.off`, `INSTAI_AUTOSTART=0`. `Autostart-On.bat` / `Autostart-Off.bat` are the double-click versions. Console text stays ASCII. Never put a symlink in the repository (a ZIP update would write it as a file); `tests/test_autostart.py` checks. `release_idle` also stops the voice servers InstAI started.

## Open-issue fixes (0.13.0; reasons in `docs/DECISIONS.md`, "Open-issue fixes")
- **A server field label is read with `pick(row, 'label')`** (`label_fa` / `label_en`), never `pick(row)` (that reads `fa` / `en`); a stage / column without both labels fails `tests/test_ui_words.py`.
- **A number in a Persian sentence goes through `n()` / `f.num` in the UI and `selftest._fd` in Python**; model names in «...» keep Latin digits.
- **Remotion looks**: a style's `motif` selects its drawn surface in `remotion/src/kit/Look.tsx` (`LOOKS`) or must be listed in `PLAIN_MOTIFS`; `tests/test_remotion.py` checks every motif of the library. A look is CSS / SVG only, deterministic per frame, close to the style's background tones, and never paints text. A new style = a `motif` that already has a look, or one new `Maker` there.
- **The art-style stage validates its look** (`ladder._checked_look`); the animatic's ladder hash is its shape, not its pictures (`preprod.animatic_shape_hash`).
- `coexist.release_idle` leaves ComfyUI's models alone while ComfyUI's own queue is busy (`ComfyClient.queue_busy`).

## Delivery (0.16; docs in `docs/DELIVERY.md`, numbers in `docs/BENCHMARKS.md`, ported from NMarketing v3.02)
- **Loudness** (`render/loudness.py`): `step_assemble` settles a FINAL render to the page's `audio.target_lufs` (new pages -14, old pages keep -16 through `pages/migrations/0004`) before the Asset is made; the result is kept in `provenance["loudness"]`. A new render path that makes a final file records the same dict.
- **Sound check** (`render/audioqc.py`, needs numpy): echo, music over the voice (stems rendered with `assemble.track_filters` + `assemble.DUCK_FILTER`), phase; the rows `audio_echo` / `audio_masking` / `audio_phase` carry `message` (fa) AND `message_en` and name the shot and the track. A new QC row needs both texts.
- **Delivery table** (`render/delivery.py`): the nine network keys; a network the episode's shape does not fit gets NO file (never a crop) unless the owner chose `fit = "blur"`. A `PublishTarget.platform` goes through `delivery.network_for`.
- **Package** (`publishing/delivery_package.py`): one folder per targeted network; the caption is never rewritten, hashtags are repaired only inside the package. SRT and covers are looked up by asset (`find_srt`, `cover_for`), never required.
- **Self-test rows** `delivery_loudness`, `delivery_echo` in `ops/pcselftest.py` (group pc, every PC).
- UI: `components/DeliveryCard.tsx` (networks card + delivery/check card), the audio form in `ProfilesTab.tsx`, `message_en` in the quality panel; keys `dl.*` in `i18n/packs/delivery.ts`.

## Audit round «ia_core» (0.15.0; reasons in `docs/DECISIONS.md`, "Audit round «ia_core»")
- **Never roll an episode back with `services.transition` from a job's `except`**: use `services.release_scripting` (compare-and-set, never raises) and let the original exception reach the worker.
- **A new technique that may not be rendered as planned** goes into `production/fallbacks.shot_fallback` (fa + en text); never write a fallback note by hand. `GET/POST /episodes/<id>/preflight` and `auto_rig` on produce make the stick-figure puppet.
- **A new automation step of the worker** = one entry in `worker.tick_steps()` + a label in `TICK_LABELS` (fa + en); it must not rely on the steps before it.
- **A new catalogue text (package, model, licence, workflow, installer item)** needs its Persian twin in `core/fa_catalog_data.py` (`tests/test_core_audit_catalog.py` checks); a hint on the System page = Persian sentence + `action` (a button) + the command in `tech`. Never put `pip install`, `Download-Models.bat --only ...` or a Windows path in a Persian sentence.
- **A job log line the owner may read** = `queue.log_job(job, english, code=..., params=...)` or `ctx.log_t(code, ...)` / `ctx.log_bi(fa, en)`; add the code to `jobs/logtext.TEXT`. Numbers in a Persian server sentence: `fa_digits.fa_numbers`.
- **The update badge** reads `GET /api/update/status` (`ops/update.py`); `INSTAI_NO_UPDATE=1` switches it off (the root conftest sets it for every test).
- **The update badge must never widen the top bar** (audit round ia_regress): its sentence is ~240 px and once pushed every page sideways on a 390 px phone. `.upd-badge` may shrink, the label hides under 760 px and the version under 560 px (the full text stays in `title` / `aria-label`), the top bar wraps under 560 px. `tests_ui/test_update_badge_layout.py` fakes the status to «available» (the QA sweep runs with the check off, so it cannot see this) and measures with a REAL narrow window, not a mobile emulator (an emulator widens `innerWidth` and hides the scroll). Any new top-bar item gets the same check.


## Cover maker (0.17.0; docs in `docs/COVERS.md`, self-test in `docs/selftests/covers.md`)
- `instai/covers/engine/` is the NMarketing thumbnail engine ported (pure Pillow + numpy, no Django, no NMarketing import: a `SOURCE:` note names the file it came from). A new layout = a function of a `Ctx` + a `StyleDef` row (`styles.py` / `styles_instai.py`) + its concept and background prompt in `hooks.py` + a note in `archetypes.py`; `tests/test_covers_engine.py` renders EVERY layout in EVERY format in both languages.
- **Persian text goes through `typo._shape` / `typo._kw` (libraqm when it works, else `fa_text`)**; use `typo.basic_layout()` in tests to force the built-in path. A font must have drawable glyphs at the Arabic presentation-form code points (Estedad does not): add one only after `tests/test_covers_text.py` passes for it.
- A cover is a `Cover` design with 1-6 versions; the job `covers.make` makes them on the CPU and - for an AI background - waits for ComfyUI (`compute.require_workflow`, a WAIT) after the cover is already usable. Versions are `Asset(role="other")`; `service.use_cover` registers the chosen one as `role="cover"` (what `publishing.export_package` ships).
- The cover API uses `?fmt=` (DRF reserves `?format=`). UI: `frontend/src/covers/` + `i18n/packs/covers.ts`; server rows are read with `pick(row, 'title' | 'label' | 'note')`.
## Motion graphics: the scene-plan engine (0.18.0; docs in `docs/MOTION.md`, decisions in `docs/DECISIONS.md`)
- A `motion_graphics` shot is DRAWN by Remotion from a SCENE PLAN (`instai/motion_plan`: components, specs, fallback, patch, plans, qa, critique, shots, jobs, api; TSX in `remotion/src/components`). `remotion/src/components/registry.ts` = `motion_plan/components.py` = `components/defs.ts` (page) = `toolchain.SCENE_COMPOSITIONS`: add a component in ALL FOUR (`tests/test_motion_plan.py` fails otherwise).
- The style enters through ONE table, `remotion/src/components/adapter.json` (read by `ctx.tsx styleFromKit` and `motionlib.py`); a new animation / family in `styles/schema.py` needs its row there. Colours: never without `readableOn` / `accentOn` (`paletteFromKit`, `colors.py` keep the two sides equal).
- Numbers on screen are examples unless a VERIFIED source is named (`specs._honesty`); a model never writes `source`. The deterministic plan (`fallback.make_plan`) needs no model and invents nothing.
- A motion shot has no keyframe; `pipeline.advance` enqueues `remotion.render` jobs with `shot_id` (`shots.enqueue`); clips are `Asset(role='shot_clip', provenance.engine='remotion')`.
- The visual critique uses InstAI's own Ollama with the owner's vision model; Ollama off = wait (`ollama_down`); never a cloud model.
- `render.mjs` has a `qa` mode (many frames, one browser, `INSTAI_QA:` geometry lines); the real acceptance run is `python -m instai.motion_plan.selftest <folder>` (57 frames + montage) and the self-test rows `motion_library` / `motion_frames` / `motion_critique`.

## Everyday-screen audit (audit round ia_ui; reasons in `docs/DECISIONS.md`, "Quality audit of the everyday screens")
- **Search has one rule in two languages**: `library.py` (`_fold`, `query_words`, `all_words_in`) and `frontend/src/library.ts` (`fold`, `queryWords`, `allWordsIn`); the idea bank adds the category / format / tag names (`bank.search_text`, `ideaHaystack`). A word of 3+ letters also matches with spaces and half-spaces removed. Change both sides together; `instai/ideabank/tag_names.py` must equal `frontend/src/ideaTags.ts` (a test checks).
- **A long list is a page, not the whole list**: ideas show `IDEA_PAGE` (24), library styles `STYLE_PAGE` (36) with «نمایش بیشتر»; the wizard's `StylePicker` takes `suggestAround` (six cards) and opens the whole gallery in a scroll box. A look's picture is `Swatch` = a lazy `<img>` over the palette gradient, never a CSS `background-image` (that asks for every picture at once).
- **Folded cards** use `components/Fold.tsx` (native `<details>`); the episode page shows the newest finished video in the «قدم بعدی» card (`pages/episode/Player.tsx`), the production tab only lists the facts of each version.
- **The version pill lives in the Shell's top bar** (normal flow), not `position: fixed`.
- **Settings keeps settings**: the catalogue of packs is on `/downloads` only; licences and workflows are the closed `LicencesFold` on `/models`. `/downloads` shows `free_gb`, asks from `big_bytes` (2 GB) and the server refuses a local download that leaves less than `spare_bytes` free (`ops.downloads.check_disk`, 409 `disk_low`).
- Remotion page: the preview is the sticky second column; a style card draws the composition in that look with `Thumbnail` only once it is near the screen (`useSeen`); `/api/remotion/code` is fetched when the code tab opens.
- UI tests for this round: `tests_ui/test_audit_ui.py` (1366 and 390 px).
- **Audit round «ia_core», second pass**: `/api/anime/candidates` is translated like the other catalogue endpoints; Persian check messages go through `fa_numbers`; episode history reasons are mapped by `frontend/src/api/eventReason.ts` (`evr.*`); Remotion setup errors by `toolchain.fa_reason`. A Persian text never holds «npm » or a command line (`tests_ui/test_core_pages*.py`).


## Word-by-word captions (0.21.0; docs `docs/CAPTIONS.md`, self-test `docs/selftests/captions.md`)
- Engine in `instai/render/` (`titles_ass`, `captions`, `contrast`, `safezones`, `srt`, `caption_previews`, `captions_check`), glue in `instai/production/captions.py`, API in `production/api_captions.py`. **Sizes are fractions of the frame height; colours come from the series look through `captions.resolve_style` and are contrast-checked - never put a colour in a preset.** Ported from NMarketing (`SOURCE:` notes); never import NMarketing.
- A page's `visual.caption_style` ({preset, mode, zone}; `classic` + `burned` = the old subtitle) and `Episode.caption_style` (override). `publishing.caption_style` is a different thing (post text tone). A render with a non-default config adds `captions.hash_part` to `pipeline.timeline_hash`; a default one keeps the old hashes.
- User text never reaches ASS raw: `titles_ass._esc` (braces, backslash). The `ass` filter always gets RELATIVE names (`ass=sub.ass:fontsdir=fonts`, ffmpeg run with `cwd=`).
- Word times are ESTIMATES unless `ShotSpec.words` (from `TTSResult.words`) are given; the result says so (`info.estimated`). New caption text keys live in `frontend/src/i18n/packs/captions.ts` (fa + en).
- **Progress lines are Persian too**: write the English `ctx.progress(fraction, "text")` as before and add its twin to `jobs/progress_text.py` (a test scans every call); the UI shows `jobNote()` (`activity.note_fa`).

## Server (light) mode + marketing insight (0.25.0; docs in `docs/SERVER-LIGHT-fa.md`, reasons in `docs/DECISIONS.md`, "Server (light) mode")
- **Two switches, both OFF on the owner's PC**: `INSTAI_LIGHT_MODE=1` (web only: no worker, nothing generated) and `INSTAI_INSIGHT=1` (Django admin + the `nm_insight` section «کنترل بازدید و بازخورد مارکتینگ»; default = the light-mode value). `instai/settings.py` adds apps, middleware, templates and `NM_INSIGHT` only when `INSIGHT_ENABLED`; `tests/test_server_mode_off.py` proves the default mode is untouched, so a change there must keep it green.
- **Anything that GENERATES must go through `jobs.queue.enqueue` or `providers.registry.get_text_provider`**: those two call `core/lightmode.refuse()` (503, code `gpu_pc_only`, «این بخش روی کامپیوترِ گرافیکی اجرا می‌شود»). A new code path that builds text/pictures/audio/video without them would work on the server by accident: route it through one, or call `lightmode.refuse()` first.
- **The banner (`instai/static/light/banner.js`) and the tracker (`/insight/t.js`) are injected by `core/views.spa` → `core/insight.inject_scripts`**; `frontend/src` is not touched (no rebuild, `.build-hash` stays valid). Do not add `instai.core.insight` calls to code that runs in a job; it is request-side only.
- **The tracker never asks anybody anything** (nm_insight 1.1.0, owner decision 2026-12-03): no consent bar, no opt-out, no privacy page, no cookie/header/DNT gate. Do NOT add one back (and do not write code that looks for `#nmi-banner`); `tests/server_mode/test_insight_admin.py` proves it.
- **A new business event** = one row in `core/insight.FLOW_RULES` (method, URL regex, nm_insight event type, name) + a row in `tests/server_mode/test_insight_flow.py`. The types are nm_insight's (`signup`, `add_to_cart`, `checkout`, `purchase`, `custom`); the funnel is made by `manage.py instai_insight_setup`. High-frequency polling endpoints belong in `NM_INSIGHT["EXCLUDE_PREFIXES"]` (settings.py).
- **Tests of the server mode** live in `tests/server_mode/` and are collected only with both switches and the `nm_insight` wheel installed; `tests/test_server_mode_launcher.py` runs them in a child pytest (skipped without the wheel). Install: `pip install /opt/nm-insight/dist/nm_insight-<ver>-py3-none-any.whl` (the wheel is proprietary and is NOT vendored into this public repository).
- **Deploy**: `deploy/server/instai-server.sh install|update|start|stop|status` (root; `INSTAI_SRC` = a git checkout, `INSTAI_PUBLIC_HOST`). Never put the credentials file, the env file or a real password into git.

## Voice tone + channel identity (0.26.0; reasons in `docs/DECISIONS.md`, "Voice tone and channel identity"; architecture section 10-d)
- **Voice tone** (`instai/voicetone`, `render/prosody.py`): a tone is `{emotion, intensity, speed, pitch, volume_db}`; levels channel (`audio.tone`) < character (`VoiceCast.tone`) < script line (`audio.tone_from_script` only) < shot (`Shot.tone`) < manual preview, merged by `plan.level_tones`. New emotion = one `Emotion` row in `catalog.EMOTIONS` + synonyms (`tests/test_voicetone.py` checks both languages and the reference chains). `narration_hash` must stay UNCHANGED for the default tone (`plan.hash_part` returns ""); a test proves the old formula.
- **Never claim a native emotion an engine does not have.** `plan.ENGINE_SUPPORT` is the one statement of what each engine takes itself; `split_for_engine` gives the rest to `prosody.process`; the provenance `tone.applied/skipped` records the truth. A new engine adapter accepts `tone=` (`accepts_tone = True`) and a matching branch in `plan.engine_params`.
- **Per-emotion reference clips** are `VoiceReference` rows with `emotion` and `base` (the base reference keeps the consent; the API copies it, one clip per emotion, a new one replaces the old after it was accepted). An emotion clip is never a character's main voice.
- **Channel identity** (`instai/chanid`): data only through `service.save` (versions; restore = a new version). A generator gets it by building its meta with `jobs/handlers/story.page_meta` or `chanid.brief.attach(meta, page)`; `agents/runner.call_json` adds `meta["identity_brief"]` to the system prompt. No (or empty) identity = nothing changes anywhere: keep it that way.
- **The drift guard** (`chanid/guard.py`): findings come from `analysis.facts` + `build_findings`; a fix is a function in `FIXES` and is looked up from a fresh finding, never from client data. It records at `ready_for_approval` / `approved` (`story/services._guard`) and refuses only APPROVAL with strictness `block`; rendering is never blocked. A new DomainError passes `message_en`.
- **The algorithm checklist and the score make no promise** (`chanid/algo.py`, `score.py`): a checklist item needs a `basis` (platform / practice / own) and the Persian texts say what the CHANNEL did; the score is adherence to its own identity.

## Voice tone + channel identity review fixes (0.27.0; reasons in `docs/DECISIONS.md`, "Review fixes of voice tone and channel identity")
- **A never-do rule is never skipped silently**: `chanid/schema.never_check` gives `words` / `sentence` (all key words in one sentence) / `none`; a `none` rule is reported (`unchecked_rules`, score note, wizard gap, form warning). `check` and `auto_words` are recomputed on every normalise; compare stored data only after `schema.normalize`.
- **No raw key in a Persian guard message**: names go through `guard._style_fa` / `_emotion_fa` / `_lang_fa` (or the UI's `emoName`).
- **The tone sync is two-way and change-driven**: `service.save` writes the audio profile only when `VOICE_KEYS` changed; any code that writes the audio profile's tone from the UI calls `chanid.service.follow_audio(page)` afterwards (never raises).
- **`narration_hash` uses `for_shot(..., legacy_speed=False)`**: the old `VoiceCast.speed` is already in the hashed voice; do not put it in the tone part again (built narration would go stale).
- **Every voice InstAI makes goes through `voicetone.speak.speak_line`** (the animatic passes `speak=_direct_speak`); a new speaking path does the same.
- **Ready tones are NMarketing's names** (`catalog.PRESETS`, `INTENSITY_STEPS`); keep the keys and Persian names identical to NMarketing's `services/audio/tone.py` (a test lists them). No NMarketing import.
- **The real-engine voice check is the self-test row `voice_tone`** (GPU group, `_READY` = a MOSS/Piper engine); the light server never speaks (503 `gpu_pc_only` is by design).
