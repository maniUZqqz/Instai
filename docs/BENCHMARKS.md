# Benchmarks (measured on the owner's machine - nothing here is invented)

This file stays empty until the benchmark has run on **Computer A** (RTX 3060 12 GB). The numbers below the line are *planning estimates
from the brief*, shown in the app labelled "estimate" until a measurement replaces them.

## How to run it
- Automatically offered by `START.bat` on the first run on a machine that has a GPU and Ollama or ComfyUI (answer Y within 30 s), or
- in the app: **System** page -> **Run benchmark** (about 30 minutes; the quick option skips the Wan video step).
- Each run writes `data\benchmarks\benchmark-<n>.md` and `.json` (also downloadable from the System page). Paste the Markdown below.
- What is timed: one FLUX image (cold + warm), one Wan 2.2 480p 81-frame shot, one 10-second Persian TTS line per available engine (Piper, MOSS),
  one LLM script draft with 2-3 candidate models (tokens/s, valid-JSON yes/no, attempts). Peak VRAM is sampled with `nvidia-smi`.
- A step whose service is missing is recorded as `skipped` with the reason, never with a made-up number.
- Once a run exists, the app's per-episode GPU-time estimates switch from "planning estimate" to "measured".

## Results

| Run | Date | Machine | Image s (cold / warm) | Wan shot s | TTS line s (engine) | LLM draft s (model, tok/s) |
|---|---|---|---|---|---|---|
| _(none yet - run on Computer A)_ | | | | | | |

## Planning estimates from the brief (NOT measurements)

| Item | Estimate | Source |
|---|---|---|
| Wan 2.2 I2V A14B fp8 + 8-step LoRA, 480p, <= 81 frames | 8-10 GPU minutes per 5 s shot on the 3060 | brief section 2 |
| 60 s episode made only of Wan shots | about 2 hours | brief section 6 |
| FLUX image 832x1472, 24 steps | 60 s (placeholder guess) | InstAI default, to be replaced |
| Layer cut-out / puppet layer | 10 s / 5 s (placeholder guess) | InstAI default |
| FFmpeg 2.5D assembly (CPU) | measured, not estimated: the 4 end-to-end render tests (incl. a 1080x1920 30 fps render of 3 short shots, preview renders, partial regeneration) take 38 s in total on the dev PC (i5-4590, 8 GB RAM, no GPU) | `tests/test_pipeline_e2e.py` |

## Delivery (0.16): loudness and sound checks (measured on the dev server, no GPU: Ubuntu 22.04, ffmpeg n8.1.3, Python 3.10, numpy 2.2; `scripts/bench_delivery.py`)

Everything below was measured; nothing is estimated. The mixes are synthetic (noise-excited syllables with moving formants, `render/audiofixtures.py`), encoded like a render: ONE pass of
`loudnorm=I=<target>:TP=-1.5:LRA=11` (what `assemble.build_filter` ends with) and AAC 160k; then `loudness.settle`.

| Mix | Target | One-pass LUFS / dBTP | Settled LUFS / dBTP | Rounds | Gain dB | Within 0.8 LU and TP <= -1 |
|---|---|---|---|---|---|---|
| A: five sentences at -14..-30 dBFS with 2.5 s and 3 s pauses | -14 | -15.2 / -1.5 | -13.9 / -1.1 | 2 | +1.8 | yes |
| A | -16 | -16.4 / -1.5 | -16.4 / -1.5 (already within 0.8: untouched) | 0 | 0 | yes |
| B: narration over a ducked music bed | -14 | -13.9 / -1.5 | -13.9 / -1.5 (untouched) | 0 | 0 | yes |
| B | -16 | -16.0 / -3.5 | -16.0 / -3.5 (untouched) | 0 | 0 | yes |
| C: narration with three loud effect bursts | -14 | -15.6 / -1.4 | -14.2 / -1.0 | 2 | +2.5 | yes |
| C | -16 | -16.4 / -1.4 | -16.4 / -1.4 (untouched) | 0 | 0 | yes |

* The one-pass filter missed -14 by 1.3 LU (A) and 1.6 LU (C); the settle pass landed within 0.1 and 0.2 LU with the true peak at the -1.0 ceiling. A file already within 0.8 LU is not touched (byte-identical).
* The pass costs one measure (about 1 s per minute of video), one or two audio-only re-encodes and a measure after each; the picture is copied.
* **Echo test** (normalised auto-correlation of the whitened, 200-3500 Hz band-limited signal at the echo lag; the line is 0.16, per shot 0.28):
  clean synthetic speech, 30 seeds, 5 s windows: highest 0.081, median 0.056; the same speech plus its own copy 150 ms later: copy at -16 dB 0.140 (below the line: not reported), -12 dB 0.226, -6 dB 0.387, equal 0.489.
  Real TTS narration (4 distinct samples of the NMarketing voice engines, 9.9-16.7 s, 5 s windows every 0.5 s; the files are not in the repository): clean highest 0.199 (one sample; its 90th percentile 0.164),
  the other three 0.078-0.128; with a -6 dB copy at 150 ms every window with speech gave 0.34-0.39. This is why the per-shot line is 0.28 (above the highest clean window) while the whole-file line stays at
  NMarketing's 0.16 with the "same lag in a third of the windows" rule.
* **Tonal guard**: strong peaks more than 25 ms from the highest one in a 6 s window: real narration clean 0-1, real narration doubled 0, noise-like synthetic speech 0, the fake narration engine (sine bursts) 9-11.
* **Music / effects over the voice** on the real assembly with the fake engines (3 shots of the fake narration at about -17 dB over 50 ms speech frames, the planned music bed at -22 dB ducked by the side-chain,
  one effect "heavy door slam" at -12 dB, not ducked): the voice is 38-39 dB above the ducked bed in every shot and 16.5 dB above the effect in its shot; the 6 dB line never fires on the default plan.
  Final render of that episode: -14.0 LUFS, true peak -6.6 dBTP (the one-pass was already on target), no echo (all 6 windows tonal), channels in phase.
* A final render of the e2e test episode (3 shots, 1080x1920, fake providers, no music) lands within 0.8 LU of -14 at the page's default; the same episode with the page saved at -16 lands within 0.8 of -16 and
  goes back to -14 when the profile is changed (the target is part of the timeline hash).
## Motion-graphics components (0.18.0; measured 2026-11-14, NOT on the owner's PC)

Where: the NMarketing server (Ubuntu 22.04, 2 CPUs, no GPU), Node.js 20.18, Remotion 4.0.538, Chromium headless shell with SOFTWARE GL (`swangle`), the real project (`remotion/`, nothing faked). The owner's PC (a real browser, probably a GPU) is expected to be faster in the browser part; the Python part is the same. Re-measure there with `python -m instai.motion_plan.selftest <folder>` (the PC self-test row `motion_frames` does it and keeps the time in its metrics).

| What | Measured |
|---|---|
| One QA frame of one component (bundle cached, one browser kept open) | 10.5 s for 2 frames including the browser start (`selftest --only title,list --sizes vertical`) |
| ONE frame of every component x 3 sizes = 57 frames, with the geometry of every text block, then `qa.py` over all of it | 187 s (`"seconds": 187.2` in the report); 57 of 57 rendered, 0 render errors |
| Bundle of the whole project (24 compositions) after a source change | about 90 s, once per change (cached under `data/remotion/bundles`) |
| An explainer episode (20 s target, 3-4 motion shots, preview size 360x640, real Remotion, real ffmpeg assembly, narration by the fake engine) | the whole production, plan + QA on real frames + render + assembly, took about 95 s in `tests/test_motion_pipeline.py -k real_toolchain_an_explainer` |
| Layout findings of the 57 frames after the fixes made in this round | 0 errors, 0 warnings, 5 notes (the 1.8 % chip text of the number components, exactly at the least size) |

The first run found, and this round fixed: the before / after wipe ended with only the «before» side visible, a dark label on a white pill turned light (a `label` in the plain style is re-checked against the PAGE background), the end labels of the line chart sat outside the card, and a scale of 0.333 made the preview render fail ("height must be an integer, 638.361").
The planning estimate in `costs.py` (`motion_cpu_per_sec` 4.0 final / 1.5 preview, 25 s fixed) is still a planning figure: the server numbers above are not the owner's PC's.

## Voice tone on the REAL MOSS-TTS (0.30, lane voicech2; processing PC «node 42», DESKTOP-D1292JE, CUDA bfloat16)

How: `scripts/voicetone_moss_probe.py plan --ref mana-cc0.wav` (CC0 neutral reference; 4 emotions × intensity 0.5/1.0, each without and with the
emotion's reference clip) → NMarketing's node tool `processing/audio/tone_probe.py --wait-idle` ran it as a hidden one-shot NM-Autopilot job (no reboot,
no window, only while no customer job was running) with the node's own MOSS venv → the takes came back as lossless FLAC → `voicetone_moss_probe.py report`
applied the production post-processing (`plan.split_for_engine("moss", …)` + `render/prosody.py`) and measured each axis against the neutral take.
One take per row (seed 7, one Persian sentence). Raw files: `/root/stage/voicech2-probe/real/` on the dev server; reports `report-ia.json` (0.29 mapping)
and `report-ia4.json` (0.30 mapping).

What the run showed and what changed in 0.30:
1. MOSS itself barely moves the delivery: temperature and the emotion clip changed rate/pitch by a few % / under 1 semitone, in no stable direction.
   So every axis comes from the post-processing (the clip is a style hint, not the carrier).
2. The pitch stage (rubberband, also asetrate) removed «air»: MOSS output (24 kHz) has a lot of energy above 9 kHz and +3 semitones made it ~6.5 dB
   darker, so «excited» came out darker than neutral; the «squeeze» compressor made «warm» up to 1.4 dB brighter. Fix: `prosody._bright_check` measures the
   whole chain against the EQ alone and adds a corrective 4 kHz shelf (`air_fix_db`, reported in `applied`). For every engine.
3. MOSS's raw brightness and rate vary from take to take (±2.7 dB, ±3–5 %), more than the medium tones' nominal size. Fix: `plan.BRIGHT_GAIN["moss"]=1.4`,
   `plan.TEMPO_GAIN["moss"]=1.5`.
4. With a clip the post-processing was halved; on MOSS the clip's own effect is small and unstable (the «sad» clip even made the take brighter), so halving
   weakened or reversed the tone. Fix: `plan.REF_POST_SHARE["moss"]=1.0` (other engines keep 0.5).
5. The report's pitch reading (`prosody.estimate_f0`, loudest 80 ms only) was off by up to 3 semitones on MOSS; the probe now uses the median of all voiced
   frames (`median_f0`).

Result: 7 of 16 rows passed with the 0.29 mapping, 14 of 16 with 0.30 (same raw takes, only the post-processing changed):

| row | rate % raw → final (nominal) | pitch st raw → final | brightness dB raw → final | loud dB final | final |
|---|---|---|---|---|---|
| ia-excited@0.5 | +2.7 → +11.9 (+6.0) | -0.2 → +0.8 (+0.9) | +0.6 → +1.5 (+1.6) | — | pass |
| ia-excited@0.5+clip | +2.7 → +11.9 (+6.0) | -0.3 → +0.7 (+0.9) | +3.1 → +3.2 (+1.6) | — | pass |
| ia-excited@1 | -3.7 → +15.0 (+12.0) | -0.8 → +1.2 (+1.8) | -1.7 → +1.6 (+3.2) | +3.7 | pass |
| ia-excited@1+clip | +1.7 → +16.9 (+12.0) | -0.2 → +1.5 (+1.8) | -0.1 → +3.2 (+3.2) | +4.7 | pass |
| ia-sad@0.5 | +2.7 → -7.3 (-6.5) | -0.9 → -1.7 (-0.7) | -0.1 → -2.0 (-1.2) | -6.2 | pass |
| ia-sad@0.5+clip | +2.7 → -7.3 (-6.5) | -0.8 → -1.5 (-0.7) | +1.2 → -0.3 (-1.2) | -7.0 | pass |
| ia-sad@1 | -1.3 → -18.9 (-13.0) | +0.0 → -1.4 (-1.4) | -1.1 → -5.6 (-2.5) | -6.1 | pass |
| ia-sad@1+clip | -4.9 → -23.5 (-13.0) | -0.5 → -1.8 (-1.4) | +1.1 → -2.9 (-2.5) | -6.9 | pass |
| ia-calm@0.5 | -1.3 → -7.2 (-4.0) | — (no claim) | — (no claim) | — | pass |
| ia-calm@0.5+clip | +0.0 → -6.2 (-4.0) | — (no claim) | — (no claim) | — | pass |
| ia-calm@1 | -3.7 → -14.3 (-8.0) | — (no claim) | -0.2 → -1.8 (-1.5) | -5.3 | pass |
| ia-calm@1+clip | -1.3 → -13.1 (-8.0) | — (no claim) | +0.9 → -1.0 (-1.5) | -5.1 | pass |
| ia-warm@0.5 | — (no claim) | — (no claim) | -3.1 → -2.6 (-1.0) | — | pass |
| ia-warm@0.5+clip | — (no claim) | — (no claim) | +1.8 → +1.3 (-1.0) | — | FAIL |
| ia-warm@1 | +2.7 → -2.0 (-3.0) | — (no claim) | -0.7 → -1.4 (-2.0) | — | pass |
| ia-warm@1+clip | +0.2 → -4.6 (-3.0) | — (no claim) | +2.6 → +0.6 (-2.0) | — | FAIL |

The remaining failures are «+clip» rows of «warm»: the synthetic warm clip of the first run was made with the old chain and was brighter than the reference,
and MOSS copied that (see the second run below). Persian naturalness is the owner's ear, not a number.

### Second node run (2026-12-21): per-emotion clips rebuilt with the fixed post-processing

The first run's synthetic clips were made with the OLD chain, so «warm» and «calm» clips were BRIGHTER than the neutral reference (+1.3 / +1.1 dB: the
compressor and the pitch stage), and MOSS copied that. The clips were rebuilt with 0.30 (`warm` now −0.4 dB, `sad` −1.4 dB) and five «+clip» rows were
generated again on node 42 (hidden NM-Autopilot job `voicech2b-moss-clips`, same seed/text). 4 of 5 rows pass after post-processing:

| row | rate % raw → final (nominal) | pitch st raw → final | brightness dB raw → final | loud dB final | final |
|---|---|---|---|---|---|
| ia2-excited@1+clip | -4.9 → +9.5 (+12.0) | +0.5 → +2.2 (+1.8) | +1.7 → +4.8 (+3.2) | +5.0 | pass |
| ia2-sad@1+clip | -9.1 → -25.0 (-13.0) | +0.5 → -0.8 (-1.4) | -1.2 → -5.2 (-2.5) | -4.6 | pass |
| ia2-calm@1+clip | -1.3 → -13.4 (-8.0) | — (no claim) | -0.9 → -2.9 (-1.5) | -5.5 | pass |
| ia2-warm@0.5+clip | — (no claim) | — (no claim) | +2.1 → +2.1 (-1.0) | — | FAIL |
| ia2-warm@1+clip | -1.0 → -5.8 (-3.0) | — (no claim) | -2.6 → -2.3 (-2.0) | — | pass |
Still open: «warm» at intensity 0.5 asks only about −1 dB of brightness (−1.4 dB on MOSS), less than MOSS's own take-to-take spread (±2.7 dB); one take of the
second run (seed 7, temperature 0.80) came out 2.1 dB brighter than neutral and the post-processing cannot pull it under neutral without overshooting every
other take. Over both runs 18 of 21 rows pass; the 3 failures are all «warm» +clip brightness (two with the old, too bright clip, one at intensity 0.5). Raw takes: `/root/stage/voicech2-probe/real2/`; report `report-ia-clip2.json`.

### Third node run (2026-12-22, 0.32): several takes per row, two reference voices, two sentences

One take per row could not decide the small tones, so this run made 60 InstAI takes with new seeds (reference `mana` CC0 and `arash` MIT, two sentences, clips rebuilt with the 0.31 chain) plus
neutral takes from the NMarketing half of the same run; the first two runs' takes are included again (their «+clip» rows only where the clip was built with the fixed chain).
The baseline is now the MEDIAN of all neutral takes with the same reference and sentence (2 to 11), and the verdict is on the median over the groups. Cell: median (nominal) groups that pass alone / groups.

| row | rate % | pitch st | brightness dB | old narrow metric dB | loud dB | verdict |
|---|---|---|---|---|---|---|
| calm@0.5 | -6.8 (-4.0) 4/5 | — (no claim) | — (no claim) | — | — (no claim) | pass |
| calm@0.5+clip | -5.2 (-4.0) 3/4 | — (no claim) | — (no claim) | — | — (no claim) | pass |
| calm@1 | -8.1 (-8.0) 5/5 | — (no claim) | -2.1 (-1.5) 5/5 | -2.6 | -3.9 (-1.0) 5/5 | pass |
| calm@1+clip | -10.2 (-8.0) 4/5 | — (no claim) | -2.0 (-1.5) 5/5 | -1.5 | -3.5 (-1.0) 5/5 | pass |
| excited@0.5 | +5.5 (+6.0) 4/4 | +0.6 (+0.9) 3/4 | +1.2 (+1.6) 4/4 | +0.5 | — (no claim) | pass |
| excited@0.5+clip | +6.0 (+6.0) 2/3 | +1.4 (+0.9) 3/3 | +2.5 (+1.6) 3/3 | +1.8 | — (no claim) | pass |
| excited@1 | +16.1 (+12.0) 4/4 | +1.4 (+1.8) 4/4 | +1.9 (+3.2) 4/4 | +1.8 | +5.2 (+1.5) 4/4 | pass |
| excited@1+clip | +4.2 (+12.0) 2/4 | +2.4 (+1.8) 4/4 | +3.0 (+3.2) 4/4 | +2.9 | +5.2 (+1.5) 4/4 | pass |
| sad@0.5 | -7.1 (-6.5) 4/4 | -1.3 (-0.7) 4/4 | -2.0 (-1.2) 4/4 | -1.5 | -5.1 (-1.0) 4/4 | pass |
| sad@0.5+clip | -8.0 (-6.5) 3/3 | -0.2 (-0.7) 2/3 | -1.4 (-1.2) 3/3 | -2.1 | -4.6 (-1.0) 3/3 | pass |
| sad@1 | -15.2 (-13.0) 4/4 | -2.3 (-1.4) 4/4 | -3.0 (-2.5) 4/4 | -3.3 | -5.4 (-2.0) 4/4 | pass |
| sad@1+clip | -13.3 (-13.0) 4/4 | -1.5 (-1.4) 4/4 | -3.1 (-2.5) 4/4 | -3.7 | -5.5 (-2.0) 4/4 | pass |
| warm@0.5 | — (no claim) | — (no claim) | -1.1 (-1.0) 4/5 | -1.1 | — (no claim) | pass |
| warm@0.5+clip | — (no claim) | — (no claim) | -0.7 (-1.0) 4/5 | -1.2 | — (no claim) | pass |
| warm@1 | -3.0 (-3.0) 4/5 | — (no claim) | -2.0 (-2.0) 5/5 | -1.9 | — (no claim) | pass |
| warm@1+clip | -3.9 (-3.0) 4/5 | — (no claim) | -1.6 (-2.0) 5/5 | -2.4 | — (no claim) | pass |

What changed in 0.32:
1. **Brightness leveller** (`voicetone/moss_level.py`): a raw MOSS take's brightness has a spread of about 1.7 dB (mostly 9-12 kHz codec hiss) and also depends on the letters of the sentence. The typical value
   is predicted from the share of sibilant letters (fitted on 12 sentences; error on an unseen sentence about 2.3 dB, 2.7 without the model) and HALF of the distance is corrected before the tone. Only MOSS, only Persian text.
2. **The corrective shelf is measured and refined once** (it landed about a third short).
3. **`TEMPO_GAIN` 1.5 for MOSS is gone**: it made «sad» −25 % instead of −13 %. With the median baseline the nominal tempo is reached.
4. **The probe's brightness metric** is now the one the post-processing itself (and NMarketing) uses: above 3 kHz against 80 Hz-3 kHz. The old one (300 Hz-3 kHz, loud frames only) did not see the 200 Hz shelf of
   «warm». It is still reported (`narrow_tilt_db`, column above), so old and new reports can be compared.

«warm» with a clip, which failed in the first two runs, now has the right direction in the median at both intensities. Limits: single takes still vary (see the pass counts); two sentences only; part of these takes was used to
fit the leveller; a male reference (86 Hz) still came out at 190-235 Hz, so the reference's pitch was not reproduced; at temperature 0.975 («excited» at full intensity) one seed dropped half of the
sentence (the rate outlier of `excited@1`), so listen to such lines. Raw takes and reports: `/root/stage/voicech2-fix-probe/` (`ev-new5/`).
