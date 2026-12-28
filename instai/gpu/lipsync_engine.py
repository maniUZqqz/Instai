#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""موتورِ لب‌خوانی: دهانِ آدمِ داخلِ ویدیو را با صدای گوینده هماهنگ می‌کند (LatentSync 1.5 روی کارتِ ۱۲ گیگ).

چرا (۱۴۰۵/۱۰/۰۷): سایت از پیش مرحلهٔ لب‌خوانی داشت، ولی نسخهٔ 1.6 را می‌خواست که ۱۸ گیگ حافظهٔ کارت لازم دارد و روی هیچ سیستمی نصب نشد؛ یعنی هرگز
اجرا نشد. نسخهٔ 1.5 با ۸ گیگ کار می‌کند. خطِ رسمی‌اش هم برای ما مناسب نبود و اینجا از نو نوشته شد:
  * صورت با MediaPipe پیدا می‌شود (Apache-2.0)؛ InsightFace که خطِ رسمی دارد برای کارِ تجاری مجاز نیست.
  * قابی که صورت ندارد (نمای کالا، پشتِ سر) دست‌نخورده می‌ماند؛ خطِ رسمی روی همان قاب کلِ کار را می‌انداخت.
  * فقط ناحیهٔ دهان و چانه برمی‌گردد؛ خطِ رسمی کلِ صورت را ۲۵۶ پیکسلی برمی‌گرداند و چشم و پوست مات می‌شد.
  * رنگِ تکهٔ تازه با پوستِ همان قاب جور می‌شود تا مرزش دیده نشود.

روند:  frames ⇒ track() ⇒ runs() ⇒ Lips.redraw() (۱۶ قاب ۱۶ قاب) ⇒ paste() ⇒ ffmpeg
خط:    python lipsync_engine.py --models DIR --pair a.mp4 a.wav o.mp4 [--pair …] [--steps 20] [--guidance 2.0] [--seed 1247] [--ffmpeg F]
چند صحنه با یک بار بار شدنِ مدل انجام می‌شود. خروجی روی stdout: «NMPROGRESS کسر پیام» و آخرش «NMRESULT [گزارش، …]».
گزارشِ هر صحنه: {"frames","faces","seconds","vram_gb","face_px"}؛ faces=0 ⇒ فایلی ساخته نمی‌شود (سایت همان تصویرِ اول را نگه می‌دارد).
که صدا می‌زند: `lipsync_jobs.py`. همتای سایت: `services/video/lipsync.py`. InstAI هنوز صحنهٔ «گویندهٔ واقعی» ندارد؛ وقتی آمد همین کار را صدا می‌زند.
"""
import argparse
import json
import math
import os
import subprocess
import sys
import time

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
#: کدِ شبکه کنارِ همین فایل؛ نامِ پوشه «vendor» نیست، چون آن نام روی گره پوشهٔ داده است و هرگز در بستهٔ کد فرستاده نمی‌شود (updates.SKIP_TOP)
VENDOR = os.path.join(HERE, "lipsync_net", "latentsync")
#: اندازهٔ صورتی که مدل می‌بیند، و تعدادِ قابِ هر پنجره
SIZE, WINDOW = 256, 16
#: جای سه نقطهٔ صورت (ابروی چپ، ابروی راست، بینی) در قابِ مدل؛ همان الگوی LatentSync، با کشیدگیِ ۲۱۰×۲۸۰ به ۲۵۶×۲۵۶
TEMPLATE = np.array([[17, 20], [58, 20], [37.5, 40]], np.float64) * 2.8
STRETCH = np.array([SIZE / 210.0, SIZE / 280.0])
#: شمارهٔ نقطه‌های MediaPipe
BROW_L, BROW_R, NOSE = (70, 63, 105, 66, 107), (336, 296, 334, 293, 300), (195, 129, 358, 4)
#: صورتِ کوچک‌تر از این (پیکسل، عرض) لب‌خوانی نمی‌خواهد: دهانش دیده نمی‌شود و تکهٔ تازه فقط لکه می‌اندازد
MIN_FACE = 56
UNET = dict(
    sample_size=64, in_channels=13, out_channels=4, center_input_sample=False, flip_sin_to_cos=True, freq_shift=0,
    down_block_types=("CrossAttnDownBlock3D", "CrossAttnDownBlock3D", "CrossAttnDownBlock3D", "DownBlock3D"),
    mid_block_type="UNetMidBlock3DCrossAttn",
    up_block_types=("UpBlock3D", "CrossAttnUpBlock3D", "CrossAttnUpBlock3D", "CrossAttnUpBlock3D"),
    block_out_channels=(320, 640, 1280, 1280), layers_per_block=2, downsample_padding=1, mid_block_scale_factor=1,
    act_fn="silu", norm_num_groups=32, norm_eps=1e-5, cross_attention_dim=384, attention_head_dim=8,
    resnet_time_scale_shift="default", use_motion_module=True, motion_module_resolutions=(1, 2, 4, 8),
    motion_module_mid_block=False, motion_module_decoder_only=False, motion_module_type="Vanilla",
    motion_module_kwargs=dict(num_attention_heads=8, num_transformer_block=1,
                              attention_block_types=("Temporal_Self", "Temporal_Self"), temporal_position_encoding=True,
                              temporal_position_encoding_max_len=24, temporal_attention_dim_div=1, zero_initialize=True),
    add_audio_layer=True)


# ---------------------------------------------------------------- هندسه (بی مدل؛ آزمونِ واحد دارد)
def affine(points):
    """ماتریسِ ۲×۳ که سه نقطهٔ صورت را روی الگوی مدل می‌نشاند (چرخش + اندازه + جابه‌جایی، بی کج شدن)."""
    a, b = np.asarray(points, np.float64), TEMPLATE
    ca, cb = a.mean(0), b.mean(0)
    sa, sb = (a - ca).std(ddof=0) or 1.0, (b - cb).std(ddof=0)
    u, _s, vt = np.linalg.svd(((a - ca) / sa).T @ ((b - cb) / sb))
    r = vt.T @ u.T
    if np.linalg.det(r) < 0:
        vt[-1] *= -1
        r = vt.T @ u.T
    m = np.hstack([sb / sa * r, (cb - sb / sa * r @ ca).reshape(2, 1)])
    return STRETCH[:, None] * m


def smooth(points, reach=2):
    """لرزشِ نقطه‌ها را با میانگینِ وزن‌دارِ قاب‌های کناری می‌گیرد؛ قابِ بی‌صورت (None) شمرده نمی‌شود و None می‌ماند."""
    out = []
    for i, p in enumerate(points):
        if p is None:
            out.append(None)
            continue
        near = [(points[j], reach + 1 - abs(i - j)) for j in range(max(0, i - reach), min(len(points), i + reach + 1))
                if points[j] is not None]
        # پرشِ بزرگ یعنی برشِ صحنه: قابِ آن‌طرفِ برش در میانگین نمی‌آید
        size = np.abs(p - p.mean(0)).max() or 1.0
        near = [(q, w) for q, w in near if np.abs(q - p).max() < size]
        out.append(sum(q * w for q, w in near) / sum(w for _q, w in near))
    return out


def runs(points, gap=3, least=4):
    """تکه‌های پیوستهٔ صورت‌دار: [(شروع، پایان)]؛ جای خالیِ تا `gap` قاب پر حساب می‌شود و تکهٔ کوتاه‌تر از `least` کنار می‌رود."""
    out, start, last = [], None, None
    for i, p in enumerate(points):
        if p is None:
            continue
        if start is None:
            start = i
        elif i - last > gap + 1:
            out.append((start, last + 1))
            start = i
        last = i
    if start is not None:
        out.append((start, last + 1))
    return [r for r in out if r[1] - r[0] >= least]


def fill(points, a, b):
    """جای خالیِ داخلِ یک تکه را میانِ دو همسایه خطی پر می‌کند."""
    known = [i for i in range(a, b) if points[i] is not None]
    for i in range(a, b):
        if points[i] is None:
            lo, hi = max(k for k in known if k < i), min(k for k in known if k > i)
            points[i] = points[lo] + (points[hi] - points[lo]) * ((i - lo) / (hi - lo))
    return points


def alpha_mask(keep):
    """نقابِ نرمِ چسباندن از نقابِ مدل (۱ = دست‌نخورده): فقط داخلِ ناحیهٔ دهان، با لبهٔ محو."""
    hole = (keep < 0.5).astype(np.float32)
    hole = cv2.erode(hole, np.ones((13, 13), np.uint8), borderType=cv2.BORDER_CONSTANT, borderValue=0)
    return np.clip(cv2.GaussianBlur(hole, (0, 0), 5), 0, 1)


def paste(frame, face, m, alpha, weight=1.0):
    """تکهٔ تازهٔ دهان را به قابِ اصلی برمی‌گرداند؛ فقط همان ناحیه عوض می‌شود. frame, face: ‏uint8/float RGB."""
    h, w = frame.shape[:2]
    inv = cv2.invertAffineTransform(m)
    corners = (inv[:, :2] @ np.array([[0, SIZE, SIZE, 0], [0, 0, SIZE, SIZE]], float) + inv[:, 2:]).T
    x0, y0 = np.maximum(np.floor(corners.min(0)).astype(int) - 2, 0)
    x1, y1 = np.minimum(np.ceil(corners.max(0)).astype(int) + 2, (w, h))
    if x1 - x0 < 4 or y1 - y0 < 4:
        return frame
    inv[:, 2] -= (x0, y0)
    size = (int(x1 - x0), int(y1 - y0))
    big = cv2.warpAffine(face.astype(np.float32), inv, size, flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    a = cv2.warpAffine(alpha, inv, size, flags=cv2.INTER_LINEAR)[..., None] * weight
    part = frame[y0:y1, x0:x1].astype(np.float32)
    frame[y0:y1, x0:x1] = np.clip(part * (1 - a) + big * a, 0, 255).astype(np.uint8)
    return frame


def match_colour(face, before, keep):
    """میانگین و شدتِ رنگِ خروجیِ مدل را روی بخشِ دست‌نخوردهٔ همان صورت اندازه می‌گیرد و همان را روی کلِ تکه درست می‌کند."""
    k = keep > 0.5
    out = face.astype(np.float32).copy()
    for c in range(3):
        a, b = out[..., c][k], before[..., c][k].astype(np.float32)
        gain = float(np.clip((b.std() + 1) / (a.std() + 1), 0.85, 1.18))
        out[..., c] = (out[..., c] - a.mean()) * gain + b.mean()
    return out


# ---------------------------------------------------------------- قاب و صورت
def read_frames(path):
    """قاب‌های RGB یکی‌یکی."""
    cap = cv2.VideoCapture(path)
    while True:
        ok, bgr = cap.read()
        if not ok:
            break
        yield cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    cap.release()


def track(path):
    """سه نقطهٔ صورتِ بزرگ‌ترین آدمِ هر قاب (یا None)، اندازهٔ صورت‌ها، و نرخِ قاب. اول کلِ قاب، بعد بُرشِ دورِ صورتِ قابِ قبل برای صورتِ دور."""
    import mediapipe as mp

    fps = cv2.VideoCapture(path).get(cv2.CAP_PROP_FPS) or 25.0
    mesh = mp.solutions.face_mesh.FaceMesh(static_image_mode=False, max_num_faces=2, refine_landmarks=False,
                                           min_detection_confidence=0.5, min_tracking_confidence=0.5)
    finder = mp.solutions.face_detection.FaceDetection(model_selection=1, min_detection_confidence=0.5)
    close = mp.solutions.face_mesh.FaceMesh(static_image_mode=True, max_num_faces=1, min_detection_confidence=0.4)
    points, sizes = [], []

    def best(result, w, h, x=0, y=0):
        top = None
        for face in result.multi_face_landmarks or []:
            p = np.array([(q.x * w + x, q.y * h + y) for q in face.landmark])
            width = np.ptp(p[:, 0])
            if top is None or width > top[0]:
                top = (width, p)
        return top

    for rgb in read_frames(path):
        h, w = rgb.shape[:2]
        top = best(mesh.process(rgb), w, h)
        if top is None:
            found = finder.process(rgb).detections or []
            boxes = [d.location_data.relative_bounding_box for d in found]
            if boxes:
                b = max(boxes, key=lambda q: q.width)
                x0, y0 = int(max(0, (b.xmin - b.width * .6) * w)), int(max(0, (b.ymin - b.height * .6) * h))
                x1, y1 = int(min(w, (b.xmin + b.width * 1.6) * w)), int(min(h, (b.ymin + b.height * 1.6) * h))
                crop = np.ascontiguousarray(rgb[y0:y1, x0:x1])
                if min(crop.shape[:2]) > 40:
                    zoom = max(1.0, 384.0 / crop.shape[1])
                    big = cv2.resize(crop, None, fx=zoom, fy=zoom, interpolation=cv2.INTER_CUBIC)
                    top = best(close.process(big), x1 - x0, y1 - y0, x0, y0)
        if top is None or top[0] < MIN_FACE:
            points.append(None)
            continue
        sizes.append(float(top[0]))
        points.append(np.array([top[1][list(g)].mean(0) for g in (BROW_L, BROW_R, NOSE)]))
    return points, sizes, fps


# ---------------------------------------------------------------- مدل
def _ear(path, device):
    """رمزگذارِ ویسپرِ tiny با خروجیِ همهٔ لایه‌ها؛ LatentSync با همین ویژگی‌ها آموزش دیده (نه با خروجیِ آخر)."""
    import torch
    import torch.nn.functional as F

    sd = torch.load(path, map_location=device, weights_only=True)["model_state_dict"]
    sd = {k[8:]: v.float() for k, v in sd.items() if k.startswith("encoder.")}
    layers = 1 + max(int(k.split(".")[1]) for k in sd if k.startswith("blocks."))
    dim = sd["conv1.weight"].shape[0]
    heads = dim // 64
    mel = torch.from_numpy(np.load(os.path.join(VENDOR, "mel_filters.npz"))["mel_80"]).to(device)

    def spectrum(wave):
        s = torch.stft(wave, 400, 160, window=torch.hann_window(400, device=device), return_complex=True)[:, :-1].abs() ** 2
        s = torch.clamp(mel @ s, min=1e-10).log10()
        return (torch.maximum(s, s.max() - 8.0) + 4.0) / 4.0

    def norm(x, name):
        return F.layer_norm(x, (dim,), sd[name + ".weight"], sd[name + ".bias"])

    def listen(wave):
        """موجِ ۱۶ کیلوهرتز ⇒ [طول ۲۰ میلی‌ثانیه، لایه‌ها، ۳۸۴]."""
        out = []
        whole = spectrum(torch.from_numpy(wave).float().to(device))
        for at in range(0, whole.shape[1], 3000):
            part = whole[:, at:at + 3000]
            n = part.shape[1]
            x = F.pad(part, (0, 3000 - n))[None]
            x = F.gelu(F.conv1d(x, sd["conv1.weight"], sd["conv1.bias"], padding=1))
            x = F.gelu(F.conv1d(x, sd["conv2.weight"], sd["conv2.bias"], stride=2, padding=1)).transpose(1, 2)
            x = x + sd["positional_embedding"]
            seen = [x]
            for i in range(layers):
                b = f"blocks.{i}."
                y = norm(x, b + "attn_ln")
                q, k, v = (F.linear(y, sd[b + f"attn.{p}.weight"], sd.get(b + f"attn.{p}.bias")).view(1, -1, heads, dim // heads).transpose(1, 2)
                           for p in ("query", "key", "value"))
                y = F.scaled_dot_product_attention(q, k, v).transpose(1, 2).reshape(1, -1, dim)
                x = x + F.linear(y, sd[b + "attn.out.weight"], sd[b + "attn.out.bias"])
                y = F.gelu(F.linear(norm(x, b + "mlp_ln"), sd[b + "mlp.0.weight"], sd[b + "mlp.0.bias"]))
                x = x + F.linear(y, sd[b + "mlp.2.weight"], sd[b + "mlp.2.bias"])
                seen.append(x)
            out.append(torch.stack(seen, 2)[0, : max(1, n // 2)])
        return torch.cat(out)

    return listen


def windows(features, count, fps, reach=2):
    """برای هر قاب، ویژگیِ صدای ۱۰۰ میلی‌ثانیه دو طرفش (همان چینشِ آموزش: ۱۰ گام × لایه‌ها)."""
    import torch

    n, out = len(features), []
    for i in range(count):
        c = int(i * 50 / fps)
        idx = [min(n - 1, max(0, j)) for j in range(c - reach * 2, c + (reach + 1) * 2)]
        out.append(features[idx].reshape(-1, features.shape[-1]))
    return torch.stack(out)


class Lips:
    """مدلِ لب‌خوانی روی کارت: `redraw(faces, audio)` شانزده صورتِ ۲۵۶ پیکسلی را با دهانِ تازه برمی‌گرداند."""

    def __init__(self, models, steps=20, guidance=2.0, seed=1247):
        import torch
        from diffusers import AutoencoderKL, DDIMScheduler

        sys.path.insert(0, os.path.join(HERE, "lipsync_net"))
        from latentsync.unet import UNet3DConditionModel

        self.t, self.steps, self.guidance = torch, steps, guidance
        self.device, self.dtype = "cuda", torch.float16
        self.unet = self._unet(UNet3DConditionModel, models).to(self.device).eval()
        self.vae = AutoencoderKL.from_pretrained(os.path.join(models, "vae"), torch_dtype=self.dtype).to(self.device).eval()
        self.vae.enable_slicing()
        self.plan = DDIMScheduler(beta_end=0.012, beta_schedule="scaled_linear", beta_start=0.00085, clip_sample=False,
                                  num_train_timesteps=1000, set_alpha_to_one=False, steps_offset=1)
        keep = cv2.imread(os.path.join(VENDOR, "mask.png"))[..., 0].astype(np.float32) / 255.0
        self.keep = cv2.resize(keep, (SIZE, SIZE), interpolation=cv2.INTER_LANCZOS4)
        self.alpha = alpha_mask(self.keep)
        g = torch.Generator(self.device).manual_seed(seed)
        self.noise = torch.randn((1, 4, 1, SIZE // 8, SIZE // 8), generator=g, device=self.device, dtype=self.dtype)
        self.gen = g

    def _unet(self, cls, models):
        """شبکه با وزنِ نیم‌دقت؛ بارِ اول از فایلِ ۵ گیگیِ اصلی ساخته و کنارش ذخیره می‌شود (بارهای بعد نصفِ حافظه و زمان)."""
        torch = self.t
        from safetensors.torch import load_file, save_file

        half = os.path.join(models, "latentsync_unet_fp16.safetensors")
        if not os.path.isfile(half):
            sd = torch.load(os.path.join(models, "latentsync_unet.pt"), map_location="cpu", weights_only=True, mmap=True)
            sd = sd.get("state_dict", sd)
            save_file({k: v.half().contiguous().clone() for k, v in sd.items()}, half + ".part")
            del sd
            os.replace(half + ".part", half)
        net = cls.from_config(dict(UNET)).half()
        missing, extra = net.load_state_dict(load_file(half), strict=False)
        missing = [k for k in missing if "pos_encoder" not in k]
        if missing:
            raise RuntimeError("lip-sync weights do not fit the network: %s" % missing[:3])
        return net

    def _encode(self, x):
        z = self.vae.encode(x.to(self.device, self.dtype)).latent_dist.sample(generator=self.gen) * 0.18215
        return z.permute(1, 0, 2, 3)[None]

    def redraw(self, faces, audio):
        """faces: ‏[۱۶، ۲۵۶، ۲۵۶، ۳] uint8. audio: ‏[۱۶، ۵۰، ۳۸۴]. خروجی: همان اندازه، float ۰..۲۵۵."""
        torch = self.t
        with torch.inference_mode():
            pix = torch.from_numpy(np.ascontiguousarray(faces)).permute(0, 3, 1, 2).float() / 127.5 - 1
            keep = torch.from_numpy(self.keep)[None, None].repeat(len(faces), 1, 1, 1)
            ref, held = self._encode(pix), self._encode(pix * keep)
            small = torch.nn.functional.interpolate(keep, size=(SIZE // 8, SIZE // 8)).to(self.device, self.dtype).permute(1, 0, 2, 3)[None]
            sound = audio.to(self.device, self.dtype)
            sound = torch.cat([torch.zeros_like(sound), sound])
            side = torch.cat([small, held, ref], 1).repeat(2, 1, 1, 1, 1)
            self.plan.set_timesteps(self.steps, device=self.device)
            z = self.noise.repeat(1, 1, len(faces), 1, 1) * self.plan.init_noise_sigma
            for t in self.plan.timesteps:
                quiet, voiced = self.unet(torch.cat([z.repeat(2, 1, 1, 1, 1), side], 1), t, encoder_hidden_states=sound).sample.chunk(2)
                z = self.plan.step(quiet + self.guidance * (voiced - quiet), t, z).prev_sample
            z = z[0].permute(1, 0, 2, 3) / 0.18215
            img = torch.cat([self.vae.decode(z[i:i + 4]).sample for i in range(0, len(z), 4)])
            return ((img.float() / 2 + 0.5).clamp(0, 1) * 255).permute(0, 2, 3, 1).cpu().numpy()


def crop_face(rgb, m):
    """صورت را در قابِ ۲۵۶ پیکسلیِ مدل می‌گذارد؛ صورتِ بزرگ اول دو برابر گرفته و بعد کوچک می‌شود تا دندانه نیفتد."""
    k = 2 if math.sqrt(abs(np.linalg.det(m[:, :2]))) < 0.75 else 1
    big = cv2.warpAffine(rgb, m * k, (SIZE * k, SIZE * k), flags=cv2.INTER_LINEAR, borderValue=(127, 127, 127))
    return big if k == 1 else cv2.resize(big, (SIZE, SIZE), interpolation=cv2.INTER_AREA)


def sync(video, audio, out, models, load, *, ffmpeg="ffmpeg", note=lambda done, text: None):
    """یک ویدیو را لب‌خوانی می‌کند و گزارش برمی‌گرداند؛ faces=0 یعنی صورتی نبود و خروجی ساخته نشد.

    load: تابعی که `Lips` را می‌دهد (بارِ اول می‌سازد)؛ پس ویدیوی بی‌صورت مدل را اصلاً بار نمی‌کند. note(کسر، پیام): پیشرفت."""
    import torch

    t0 = time.time()
    points, sizes, fps = track(video)
    points = smooth(points)
    spans = runs(points)
    report = {"frames": len(points), "faces": sum(b - a for a, b in spans), "fps": round(fps, 3),
              "face_px": round(float(np.median(sizes)), 1) if sizes else 0.0}
    note(0.1, "faces %d/%d" % (report["faces"], report["frames"]))
    if not spans:
        return report
    for a, b in spans:
        fill(points, a, b)
    raw = subprocess.run([ffmpeg, "-nostdin", "-loglevel", "error", "-i", audio, "-f", "s16le", "-ac", "1", "-ar", "16000", "-"],
                         capture_output=True, check=True).stdout
    wave = np.frombuffer(raw, np.int16).astype(np.float32) / 32768.0
    sound = windows(_ear(os.path.join(models, "whisper", "tiny.pt"), "cuda")(wave), len(points), fps).cpu()
    lips = load()
    note(0.25, "model ready")
    #: پنجره‌های ۱۶ قابی؛ پنجرهٔ آخر از انتهای تکه عقب می‌آید تا قابِ تکراری نسازد
    plan, at = {}, 0
    for a, b in spans:
        for s in range(a, b, WINDOW):
            plan[s] = (a, b, min(b, s + WINDOW))
    writer, buffer, active = None, [], None

    def flush():
        a, b, end = active
        first = end - len(buffer)
        mats = [affine(points[i]) for i in range(first, end)]
        faces = np.stack([crop_face(f, m) for f, m in zip(buffer, mats)])
        pad = WINDOW - len(faces)
        idx = list(range(len(faces))) + [len(faces) - 1] * pad
        new = lips.redraw(faces[idx], sound[[first + i for i in idx]])[:len(faces)]
        for k, (f, m) in enumerate(zip(buffer, mats)):
            i = first + k
            # ورود و خروجِ نرم فقط وقتی صورت وسطِ ویدیو پیدا یا گم می‌شود
            w = min(1.0 if a == 0 else (i - a + 1) / 4, 1.0 if b == len(points) else (b - i) / 4, 1.0)
            writer.stdin.write(paste(f, match_colour(new[k], faces[k], lips.keep), m, lips.alpha, w).tobytes())

    for i, rgb in enumerate(read_frames(video)):
        if writer is None:
            h, w = rgb.shape[:2]
            writer = subprocess.Popen([ffmpeg, "-nostdin", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}",
                                       "-r", str(fps), "-i", "-", "-an", "-c:v", "libx264", "-crf", "14", "-preset", "medium",
                                       "-pix_fmt", "yuv420p", out], stdin=subprocess.PIPE)
        if i in plan:
            active, buffer = plan[i], []
        if active:
            buffer.append(rgb)
            if i + 1 == active[2]:
                flush()
                at += len(buffer)
                note(0.25 + 0.73 * at / report["faces"], "%d/%d" % (at, report["faces"]))
                active, buffer = None, []
        else:
            writer.stdin.write(rgb.tobytes())
    writer.stdin.close()
    if writer.wait():
        raise RuntimeError("ffmpeg could not write the video")
    report.update(seconds=round(time.time() - t0, 1), vram_gb=round(torch.cuda.max_memory_allocated() / 2 ** 30, 2))
    return report


def selftest(models, load):
    """آزمونِ خودکار بی ویدیو و بی چهرهٔ آدم: یک پنجرهٔ ۱۶ قابیِ ساختگی از کلِ مدل می‌گذرد.

    می‌سنجد که وزن‌ها بار می‌شوند، در حافظهٔ کارت جا می‌شوند، خروجی عددِ سالم است و بیرونِ دهان دست نمی‌خورد. خروجی: گزارش با `checks`."""
    import torch

    t0 = time.time()
    y, x = np.mgrid[0:SIZE, 0:SIZE].astype(np.float32) / SIZE
    face = np.stack([150 + 60 * x, 110 + 50 * y, 90 + 40 * x * y], -1)
    face[((x - 0.5) / 0.12) ** 2 + ((y - 0.72) / 0.05) ** 2 < 1] = (150, 60, 60)
    faces = np.repeat(face.astype(np.uint8)[None], WINDOW, 0)
    wave = np.sin(np.arange(16000) * 2 * np.pi * 180 / 16000).astype(np.float32) * 0.3
    sound = windows(_ear(os.path.join(models, "whisper", "tiny.pt"), "cuda")(wave), WINDOW, 16.0).cpu()
    lips = load()
    new = lips.redraw(faces, sound)
    outside = float(np.abs(new - faces)[:, lips.keep > 0.99].mean())
    checks = [{"name": "shape", "ok": new.shape == faces.shape, "detail": str(new.shape)},
              {"name": "finite", "ok": bool(np.isfinite(new).all()), "detail": "%.1f..%.1f" % (float(new.min()), float(new.max()))},
              {"name": "outside-the-mouth", "ok": outside < 25, "detail": "%.1f of 255" % outside}]
    return {"checks": checks, "ok": all(c["ok"] for c in checks), "frames": WINDOW, "faces": WINDOW, "seconds": round(time.time() - t0, 1),
            "vram_gb": round(torch.cuda.max_memory_allocated() / 2 ** 30, 2)}


def main(argv=None):
    """خطِ فرمان؛ خطای یک صحنه بقیه را متوقف نمی‌کند."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", required=True)
    ap.add_argument("--pair", nargs=3, action="append", default=[], metavar=("VIDEO", "AUDIO", "OUT"))
    ap.add_argument("--selftest", action="store_true", help="one synthetic window through the whole model; no video needed")
    ap.add_argument("--steps", type=int, default=20)
    ap.add_argument("--guidance", type=float, default=2.0)  # ۲٫۰: دهان در سکوت بسته می‌ماند و در حرف باز می‌شود (سنجیده ۱۴۰۵/۱۰/۰۷)؛ ۱٫۵ حرکت را کم می‌کرد
    ap.add_argument("--seed", type=int, default=1247)
    ap.add_argument("--ffmpeg", default="ffmpeg")
    a = ap.parse_args(argv)
    box, rows = {}, []

    def load():
        if "lips" not in box:
            box["lips"] = Lips(a.models, a.steps, a.guidance, a.seed)
        return box["lips"]

    if a.selftest:
        rows.append(selftest(a.models, load))
    for n, (video, audio, out) in enumerate(a.pair):
        def note(done, text, n=n):
            print("NMPROGRESS %.3f %d/%d %s" % ((n + done) / len(a.pair), n + 1, len(a.pair), text), flush=True)

        try:
            rows.append(sync(video, audio, out, a.models, load, ffmpeg=a.ffmpeg, note=note))
        except Exception as exc:  # noqa: BLE001 - یک صحنهٔ خراب صحنه‌های دیگر را از کار نمی‌اندازد
            rows.append({"error": "%s: %s" % (type(exc).__name__, str(exc)[:300])})
    print("NMRESULT " + json.dumps(rows), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
