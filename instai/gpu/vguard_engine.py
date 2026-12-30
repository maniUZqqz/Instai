#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""«چشمِ همهٔ فریم‌ها» روی سرورِ پردازش: از هر فریمِ کلیپ مشاهده برمی‌دارد و هیچ حکمی نمی‌دهد.

چه می‌کند: آدم‌ها و اشیا (YOLOX-s)، ۱۳۳ نقطهٔ بدن/دست/صورتِ هر آدم (DWPose)، چهره‌ها و شباهتشان به نخستین چهره (YuNet + SFace)،
دست‌ها (Grounding DINO، برای دیدنِ دستِ سوم؛ نقطه‌های بدن برای هر نفر همیشه دو دست گزارش می‌کنند) و
حرکت (جریانِ نوری: باقیماندهٔ بازسازی، حرکتِ دوربین) را فریم‌به‌فریم می‌نویسد.
ورودی: ``--video`` فایلِ کلیپ، ``--models`` پوشهٔ مدل‌ها (زیرپوشه‌های vguard و multiangle)، ``--out`` فایلِ JSON.
خروجی: observations.json؛ قانون‌ها و حکم در سایت است (``backend/services/video/guard_core.py``).
با ``--clean`` و ``--ffmpeg``: اگر مدل روی لباس نشانِ یک برند کشیده باشد (``brandmark.py``)، همان کلیپ بی آن نشان هم نوشته می‌شود و کلیدِ ``marks`` می‌آید؛
``--own`` عکسِ کالای مشتری است: اگر خودش این نشان را دارد، چیزی پاک نمی‌شود.
که صدا می‌زند: ``vguard_jobs.py`` (کارِ ``vguard.scan``)؛ با پایتونِ محیطِ multiangle اجرا می‌شود (numpy، OpenCV، onnxruntime).
مدل‌ها همه مجوزِ Apache-2.0/MIT دارند (downloads/vguard.json). روی CPU اجرا می‌شود تا با ComfyUI سرِ حافظهٔ کارت دعوا نکند.
"""
import argparse
import json
import os
import sys
import time

import cv2
import numpy as np

import brandmark

VERSION = 1
DET_FILE = "object_detection_yolox_2022nov.onnx"
POSE_FILE = "dw-ll_ucoco_384.onnx"
FACE_REC_FILE = "face_recognition_sface_2021dec.onnx"
FACE_DET_FILE = "face_detection_yunet_2023mar.onnx"
HANDS_FILE = "grounding_dino_tiny_uint8.onnx"            # نبودنش چیزی را نمی‌اندازد: فقط دست‌ها شمرده نمی‌شوند
HANDS_EVERY = 16                       # در کلیپ یک فریم از هر ثانیه (هر بار چند ثانیه کارِ پردازنده)؛ عکس‌ها (کلیپِ تا ۱۲ فریم) همه
HANDS_CONF = 0.25
MAX_FRAMES = 481                       # ۳۰ ثانیه در ۱۶ فریم؛ کلیپ‌های خطِ تولید ۵ تا ۱۰ ثانیه‌اند
MAX_PEOPLE = 4                         # ژست فقط برای بزرگ‌ترین‌ها
#: میانگینِ اطمینانِ بینی، چشم‌ها و شانه‌ها وقتی نقطه‌های تن روی کلِ عکس خوانده می‌شود. سنجیده روی ۱۱۰ عکس (۱۴۰۵/۱۰/۰۸): بی‌آدم‌ها (گل، دمبل، ربات، نوشته) تا ۰٫۴۱، تک‌آدم‌ها از ۰٫۶۲
WHOLE_CONF = 0.55
POSE_W, POSE_H = 288, 384
FLOW_W = 256


def session(path, provider, threads, lean=False):
    """نشستِ onnxruntime روی CPU (یا DirectML اگر خواسته و موجود باشد). ``lean``: حافظهٔ کارِ قبلی نگه داشته نشود (مدلِ بزرگِ کم‌کار)."""
    import onnxruntime as ort

    opts = ort.SessionOptions()
    opts.intra_op_num_threads = threads
    opts.log_severity_level = 3
    if lean:
        opts.enable_cpu_mem_arena = False
        opts.enable_mem_pattern = False
    providers = ["CPUExecutionProvider"]
    if provider == "dml" and "DmlExecutionProvider" in ort.get_available_providers():
        providers = ["DmlExecutionProvider"] + providers
        opts.enable_mem_pattern = False
    return ort.InferenceSession(path, sess_options=opts, providers=providers)


def yolox_detect(sess, frame, conf=0.3):
    """YOLOX-s (OpenCV Zoo): خروجیِ خام روی شبکه‌های ۸/۱۶/۳۲ را باز می‌کند ⇒ [(کلاس، امتیاز، [x1,y1,x2,y2])]."""
    h, w = frame.shape[:2]
    ratio = min(640.0 / h, 640.0 / w)
    canvas = np.full((640, 640, 3), 114, np.float32)
    small = cv2.resize(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB), (int(w * ratio), int(h * ratio)))
    canvas[:small.shape[0], :small.shape[1]] = small
    out = sess.run(None, {sess.get_inputs()[0].name: canvas.transpose(2, 0, 1)[None]})[0][0]
    grids, strides = [], []
    for s in (8, 16, 32):
        n = 640 // s
        xv, yv = np.meshgrid(np.arange(n), np.arange(n))
        grids.append(np.stack((xv, yv), 2).reshape(-1, 2))
        strides.append(np.full((n * n, 1), s))
    grid, stride = np.concatenate(grids), np.concatenate(strides)
    xy = (out[:, :2] + grid) * stride
    wh = np.exp(out[:, 2:4]) * stride
    scores = out[:, 4:5] * out[:, 5:]
    cls = scores.argmax(1)
    best = scores[np.arange(len(cls)), cls]
    keep = best >= conf
    if not keep.any():
        return []
    xy, wh, cls, best = xy[keep], wh[keep], cls[keep], best[keep]
    boxes = np.concatenate([(xy - wh / 2) / ratio, wh / ratio], 1)          # x, y, w, h برای NMS
    idx = cv2.dnn.NMSBoxesBatched(boxes.tolist(), best.tolist(), cls.tolist(), conf, 0.55)
    out_list = []
    for i in np.array(idx).reshape(-1):
        x, y, bw, bh = boxes[i]
        out_list.append((int(cls[i]), float(best[i]),
                         [max(0.0, float(x)), max(0.0, float(y)), min(w, float(x + bw)), min(h, float(y + bh))]))
    out_list.sort(key=lambda d: -d[1])
    return out_list


def pose(sess, frame, box):
    """DWPose برای یک کادرِ آدم ⇒ آرایهٔ ۱۳۳×۳ (x، y در پیکسلِ فریم، اطمینان)."""
    x1, y1, x2, y2 = box
    cx, cy = (x1 + x2) / 2.0, (y1 + y2) / 2.0
    bw, bh = (x2 - x1) * 1.25, (y2 - y1) * 1.25
    aspect = POSE_W / float(POSE_H)
    if bw > bh * aspect:
        bh = bw / aspect
    else:
        bw = bh * aspect
    m = np.array([[POSE_W / bw, 0, -(cx - bw / 2) * POSE_W / bw], [0, POSE_H / bh, -(cy - bh / 2) * POSE_H / bh]], np.float32)
    crop = cv2.warpAffine(frame, m, (POSE_W, POSE_H), flags=cv2.INTER_LINEAR)
    img = cv2.cvtColor(crop, cv2.COLOR_BGR2RGB).astype(np.float32)
    img = (img - np.array([123.675, 116.28, 103.53], np.float32)) / np.array([58.395, 57.12, 57.375], np.float32)
    sx, sy = sess.run(None, {sess.get_inputs()[0].name: img.transpose(2, 0, 1)[None]})
    ix, iy = sx[0].argmax(1), sy[0].argmax(1)
    conf = np.minimum(sx[0].max(1), sy[0].max(1))
    px = ix / 2.0 * bw / POSE_W + cx - bw / 2
    py = iy / 2.0 * bh / POSE_H + cy - bh / 2
    return np.stack([px, py, conf], 1)


def unseen(sess, frame):
    """آدمی که YOLOX ندید: نقطه‌های تن روی کلِ عکس خوانده می‌شود و اگر سر و شانه‌ها روشن بودند همان آدم است. خروجی: ``{"box", "score", "kp"}`` یا None.

    چرا: YOLOX زنِ کارتونیِ روسری‌دار و آدمِ خوابیده را هیچ ندید؛ پس نه دستِ سومش شمرده می‌شد و نه سر و سینه‌اش برای نمای بعد بریده می‌شد. دو نفرِ کنارِ هم این‌جا رد می‌شوند (اطمینان ۰٫۲۴ تا ۰٫۴۴)."""
    h, w = frame.shape[:2]
    kp = pose(sess, frame, [0, 0, w, h])
    score = float(kp[[0, 1, 2, 5, 6], 2].mean())
    if score < WHOLE_CONF:
        return None
    sure = kp[kp[:, 2] >= 0.35]
    (x1, y1), (x2, y2) = sure[:, :2].min(0), sure[:, :2].max(0)
    mx, my = 0.08 * (x2 - x1), 0.08 * (y2 - y1)                # نقطه‌ها روی مفصل‌اند، نه لبهٔ تن
    return {"box": [round(float(v)) for v in (max(0, x1 - mx), max(0, y1 - my), min(w, x2 + mx), min(h, y2 + my))], "score": round(score, 2),
            "kp": [[round(float(x)), round(float(y)), round(float(c), 2)] for x, y, c in kp]}


class Hands:
    """Grounding DINO tiny با پرسشِ ثابتِ «hand.» ⇒ [[x1, y1, x2, y2, امتیاز]] در پیکسلِ فریم؛ در عکس و نقاشی هر دو کار می‌کند.

    سنجیده (۱۴۰۵/۱۰/۰۸): MediaPipe Palm دستِ نقاشی‌شده را ندید، OWLv2 هیچ‌کدام را؛ این مدل عکس‌های سه‌دست را از سالم‌ها جدا کرد."""

    SIDE = 800
    WORDS = (101, 2192, 1012, 102)                          # [CLS] hand . [SEP] در واژه‌نامهٔ BERT
    MEAN, STD = np.array([0.485, 0.456, 0.406], np.float32), np.array([0.229, 0.224, 0.225], np.float32)

    def __init__(self, path, provider, threads):
        self.sess = session(path, provider, threads, lean=True)

    def read(self, frame):
        """دست‌های یک فریم، مطمئن‌ترین اول؛ حداکثر دوازده."""
        h, w = frame.shape[:2]
        k = self.SIDE / float(max(h, w))
        nh, nw = max(1, int(h * k)), max(1, int(w * k))
        canvas = np.zeros((self.SIDE, self.SIDE, 3), np.uint8)
        canvas[:nh, :nw] = cv2.resize(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB), (nw, nh), interpolation=cv2.INTER_AREA)
        ids, mask = np.array([self.WORDS], np.int64), np.zeros((1, self.SIDE, self.SIDE), np.int64)
        mask[:, :nh, :nw] = 1
        given = {"pixel_values": ((canvas.astype(np.float32) / 255.0 - self.MEAN) / self.STD).transpose(2, 0, 1)[None], "pixel_mask": mask,
                 "input_ids": ids, "token_type_ids": np.zeros_like(ids), "attention_mask": np.ones_like(ids)}
        logits, boxes = self.sess.run(["logits", "pred_boxes"], {i.name: given[i.name] for i in self.sess.get_inputs()})
        score = 1.0 / (1.0 + np.exp(-np.clip(logits[0, :, 1].astype(np.float64), -60, 60)))      # ستونِ ۱: واژهٔ hand
        keep = score >= HANDS_CONF
        cx, cy, bw, bh = (boxes[0, keep] * np.array([w, h, w, h], np.float32)).T
        found = np.stack([cx - bw / 2, cy - bh / 2, bw, bh], 1)
        score = score[keep]
        if not len(score):
            return []
        order = np.array(cv2.dnn.NMSBoxes(found.tolist(), score.tolist(), HANDS_CONF, 0.45)).reshape(-1)[:12]
        return [[round(float(found[i][0])), round(float(found[i][1])), round(float(found[i][0] + found[i][2])), round(float(found[i][1] + found[i][3])),
                 round(float(score[i]), 2)] for i in order]


class Faces:
    """YuNet + SFace: چهره‌های هر فریم و شباهتِ هر کدام به نزدیک‌ترین چهرهٔ مرجع (نخستین دیدارِ خوبِ هر آدم)."""

    def __init__(self, det_path, rec_path):
        self.det = cv2.FaceDetectorYN.create(det_path, "", (320, 320), 0.6, 0.3, 50)
        self.rec = cv2.FaceRecognizerSF.create(rec_path, "")
        self.refs = []                                      # [(مرکز، بردار)]

    def read(self, frame):
        h, w = frame.shape[:2]
        self.det.setInputSize((w, h))
        _n, found = self.det.detect(frame)
        out = []
        for row in (found if found is not None else []):
            x, y, fw, fh = [float(v) for v in row[:4]]
            item = {"box": [round(x), round(y), round(x + fw), round(y + fh)], "score": round(float(row[-1]), 2), "sim": None, "ref": None}
            if fh >= 40 and row[-1] >= 0.75:                # چهرهٔ ریز هویت ندارد
                vec = self.rec.feature(self.rec.alignCrop(frame, row)).flatten()
                vec = vec / (np.linalg.norm(vec) + 1e-9)
                centre = (x + fw / 2, y + fh / 2)
                near = [(np.hypot(centre[0] - c[0], centre[1] - c[1]) / max(1.0, fw), i) for i, (c, _v) in enumerate(self.refs)]
                near = min(near) if near else None
                if near is None or near[0] > 2.0:
                    self.refs.append([centre, vec])
                    item["ref"], item["sim"] = len(self.refs) - 1, 1.0
                else:
                    i = near[1]
                    self.refs[i][0] = centre                # جای آدم دنبال می‌شود، بردارِ مرجع همان نخستین است
                    item["ref"], item["sim"] = i, round(float(np.dot(vec, self.refs[i][1])), 3)
            out.append(item)
        return out


class Motion:
    """جریانِ نوری میانِ دو فریمِ پشتِ‌سرهم: چقدر حرکت هست، دوربین چقدر جابه‌جا شده و چقدر از تصویر با هیچ حرکتی توضیح داده نمی‌شود."""

    def __init__(self):
        self.prev = None
        self.first = None
        self.dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)

    def read(self, frame):
        h, w = frame.shape[:2]
        size = (FLOW_W, max(2, int(round(h * FLOW_W / float(w) / 2)) * 2))
        grey = cv2.cvtColor(cv2.resize(frame, size, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
        if self.prev is None:
            self.prev = self.first = grey
            return {"diff": 0.0, "mag": 0.0, "res": 0.0, "bad": 0.0, "blob": 0.0, "blob_box": None, "cam": 0.0, "local": 0.0,
                    "from_first": 0.0}
        flow = self.dis.calc(grey, self.prev, None)          # از فریمِ حاضر به پیشین: برای بازسازیِ حاضر از پیشین
        gh, gw = grey.shape
        xs, ys = np.meshgrid(np.arange(gw, dtype=np.float32), np.arange(gh, dtype=np.float32))
        warped = cv2.remap(self.prev, xs + flow[..., 0], ys + flow[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        residual = cv2.GaussianBlur(cv2.absdiff(grey, warped), (5, 5), 0)
        bad = (residual > 22).astype(np.uint8)
        count, _lab, stats, _c = cv2.connectedComponentsWithStats(bad, 8)
        blob, blob_box = 0.0, None
        if count > 1:
            i = 1 + int(stats[1:, cv2.CC_STAT_AREA].argmax())
            blob = stats[i, cv2.CC_STAT_AREA] / float(gw * gh)
            x, y, bw, bh = stats[i, :4]
            blob_box = [round(x / gw, 3), round(y / gh, 3), round((x + bw) / gw, 3), round((y + bh) / gh, 3)]
        src = np.stack([xs[::8, ::8], ys[::8, ::8]], -1).reshape(-1, 2).astype(np.float32)
        dst = src + flow[::8, ::8].reshape(-1, 2).astype(np.float32)
        affine, _in = cv2.estimateAffinePartial2D(src, dst, method=cv2.RANSAC, ransacReprojThreshold=1.0)
        if affine is None:
            affine = np.array([[1, 0, 0], [0, 1, 0]], np.float64)
        cam = (np.stack([xs, ys], -1) @ affine[:, :2].T + affine[:, 2]) - np.stack([xs, ys], -1)
        own = np.hypot(flow[..., 0] - cam[..., 0], flow[..., 1] - cam[..., 1])
        out = {
            "diff": round(float(cv2.absdiff(grey, self.prev).mean()), 2),
            "mag": round(float(np.hypot(flow[..., 0], flow[..., 1]).mean()) / gw * 100, 3),
            "res": round(float(residual.mean()), 2),
            "bad": round(float(bad.mean()), 4),
            "blob": round(float(blob), 4), "blob_box": blob_box,
            "cam": round(float(np.hypot(*cam.reshape(-1, 2).T).mean()) / gw * 100, 3),
            "local": round(float((own > gw * 0.02).mean()), 4),           # سهمِ پیکسل‌هایی که جدا از دوربین تند حرکت می‌کنند
            "from_first": round(float(cv2.absdiff(grey, self.first).mean()), 2),
        }
        self.prev = grey
        return out


def scan(video, models, out_path, provider="cpu", threads=0, say=None, clean="", ffmpeg="", own=""):
    """همهٔ فریم‌های کلیپ را می‌خواند و observations.json را می‌نویسد ⇒ خلاصه (dict). ``clean``: جای کلیپِ بی‌نشان (``unbrand``)."""
    say = say or (lambda frac, msg: None)
    t0 = time.time()
    threads = threads or max(1, (os.cpu_count() or 4) // 2)
    cv2.setNumThreads(threads)
    vg = os.path.join(models, "vguard")
    det = session(os.path.join(vg, DET_FILE), provider, threads)
    pos = session(os.path.join(vg, POSE_FILE), provider, threads)
    faces = Faces(os.path.join(models, "multiangle", FACE_DET_FILE), os.path.join(vg, FACE_REC_FILE))
    motion = Motion()
    hands, hands_path = None, os.path.join(vg, HANDS_FILE)   # تنبل: کلیپِ بی‌آدم مدلِ ۲۰۰ مگابایتی را بار نمی‌کند
    cap = cv2.VideoCapture(video)
    if not cap.isOpened():
        raise RuntimeError("the video could not be opened")
    fps = cap.get(cv2.CAP_PROP_FPS) or 16.0
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    rows, near = [], []                                      # لکه‌های هر قاب برای brandmark، و آخرین کادرِ آدم‌ها
    frames, width, height, blind = [], 0, 0, False           # blind: آدمِ این کلیپ را از همان فریمِ اول فقط نقطه‌های تن می‌بینند
    while len(frames) < MAX_FRAMES:
        ok, frame = cap.read()
        if not ok:
            break
        height, width = frame.shape[:2]
        found = yolox_detect(det, frame)
        people = []
        persons = sorted((d for d in found if d[0] == 0 and d[1] >= 0.45),
                         key=lambda d: -(d[2][2] - d[2][0]) * (d[2][3] - d[2][1]))[:MAX_PEOPLE]
        for _c, score, box in persons:
            kp = pose(pos, frame, box)
            people.append({"box": [round(v) for v in box], "score": round(score, 2),
                           "kp": [[round(float(x)), round(float(y)), round(float(c), 2)] for x, y, c in kp]})
        if not people and (blind or not frames or 0 < total <= 12):
            him = unseen(pos, frame)
            people, blind = [him] if him else [], blind or bool(him)
        frames.append({
            "people": people, "faces": faces.read(frame), "flow": motion.read(frame),
            "objects": [[c, round(s, 2), [round(v) for v in b]] for c, s, b in found if c != 0][:8],
        })
        if clean and ffmpeg:
            near = [p["box"] for p in people] or near
            rows.append(brandmark.look(frame, near, heads(people)))
        if people and os.path.isfile(hands_path) and (0 < total <= 12 or (len(frames) - 1) % HANDS_EVERY == 0):
            hands = hands or Hands(hands_path, provider, threads)
            frames[-1]["hands"] = hands.read(frame)          # کلید نباشد ⇒ «این فریم شمرده نشد»
        if len(frames) % 8 == 0:
            say(min(0.97, len(frames) / float(max(total, len(frames)))), "frames %d/%d" % (len(frames), total))
    cap.release()
    if len(frames) < 2:
        raise RuntimeError("fewer than two frames could be read")
    data = {"version": VERSION, "fps": round(float(fps), 3), "width": width, "height": height, "frames": frames}
    marks = unbrand(video, rows, (height, width), fps, clean, ffmpeg, own)
    data.update({"marks": marks} if marks else {})
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, separators=(",", ":"))
    return {"frames": len(frames), "seconds": round(time.time() - t0, 1), "provider": pos.get_providers()[0]}


def heads(people):
    """کادرِ سرِ هر آدم از نقطه‌های سر و صورتش، با موها ⇒ [(x0, y0, x1, y1)]."""
    out = []
    for p in people:
        pts = [k for n, k in enumerate(p["kp"]) if (n < 5 or 23 <= n < 91) and k[2] >= 0.3]
        if len(pts) >= 3:
            xs, ys = [k[0] for k in pts], [k[1] for k in pts]
            w, h = max(xs) - min(xs), max(ys) - min(ys)
            side = max(w * 0.2, h * 0.5)                          # نیم‌رخ: پشتِ سر دورتر از نقطه‌هاست
            out.append((min(xs) - side, min(ys) - h * 0.8, max(xs) + side, max(ys) + h * 0.1))
    return out


def unbrand(video, rows, size, fps, clean, ffmpeg, own=""):
    """نشانِ برندی که مدل روی لباس کشیده پیدا و در ``clean`` پاک می‌شود ⇒ {count, frames, cleaned} یا None. خطا ⇒ None (نگهبان نمی‌افتد)."""
    try:
        count, todo = brandmark.plan(rows, size) if rows else (0, {})
        if not count:
            return None
        photo = cv2.imdecode(np.fromfile(own, np.uint8), cv2.IMREAD_COLOR) if own and os.path.isfile(own) else None
        if photo is not None and brandmark.has_mark(photo):
            return {"count": count, "frames": len(todo), "cleaned": False, "own": True}
        return {"count": count, "frames": len(todo), "cleaned": brandmark.clean_file(video, clean, todo, size, fps, ffmpeg)}
    except Exception as exc:  # noqa: BLE001 - یک وارسیِ اضافه هرگز سنجشِ کلیپ را نمی‌شکند
        print("brandmark failed: %s" % exc, flush=True)
        return None


def main(argv=None):
    """خطِ فرمان: NMPROGRESS/NMRESULT/NMERROR مثلِ موتورِ چندزاویه."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", required=True, nargs="+")
    ap.add_argument("--models", required=True)
    ap.add_argument("--out", required=True, nargs="+")
    ap.add_argument("--provider", default="cpu", choices=("cpu", "dml"))
    ap.add_argument("--threads", type=int, default=0)
    ap.add_argument("--clean", nargs="*", default=[], help="where to write each clip without invented brand marks")
    ap.add_argument("--ffmpeg", default="")
    ap.add_argument("--own", default="", help="the customer's product photo: a mark it carries itself is never removed")
    args = ap.parse_args(argv)

    def say(frac, msg):
        print("NMPROGRESS %.3f 0 %s" % (frac, msg), flush=True)

    try:
        blank = args.clean + [""] * (len(args.video) - len(args.clean))
        results = [scan(v, args.models, o, args.provider, args.threads, say, c, args.ffmpeg, args.own) for v, o, c in zip(args.video, args.out, blank)]
    except Exception as exc:  # noqa: BLE001
        print("NMERROR " + json.dumps({"code": "engine", "message": str(exc)[:300]}), flush=True)
        return 1
    print("NMRESULT " + json.dumps(results[0]), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
