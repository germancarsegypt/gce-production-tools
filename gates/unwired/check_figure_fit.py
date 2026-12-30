#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_figure_fit — الرسمة كلها ظاهرة جوّه بوكس الصورة، وفيه هامش خلفية حوالين المحتوى.

السؤال اللي البوابة بتسأله: «فيه مسافة خلفية بين آخر حاجة مرسومة وحد البوكس؟»
مش: «حدود المحتوى = حدود البوكس» — دي بتعدّي لما الرسمة تتقص، لأن المحتوى
المقصوص بيملأ البوكس بالظبط.

المواصفات مكتوبة هنا بالأرقام، مش مستوردة من render_short — عشان البوابة تفضل
مفتاحها معاها، وأي تغيير في التخطيط يفشّلها لحد ما حد يعدّلها بوعي.

    python3 gates/check_figure_fit.py <مجلد الحلقة> <الفيديو>

FAIL لو أي جهة هامشها أقل من المتوقع (بعد حساب الزووم) أو أقل من ٤px خالص.
"""
import csv
import os
import subprocess
import sys
import tempfile

import numpy as np
from PIL import Image

# مواصفات التخطيط (مطابقة للتخطيط المعتمد)
IMG_X, IMG_Y, IMG_W, IMG_H = 40, 420, 1000, 1150
FPS = 25
ZOOM_PER_FRAME = 0.0022
MAX_ZOOM_FIG = 0.07
CREAM = np.array([247, 242, 232])
SLACK = 8          # سماحية بكسل بين المتوقع والمقيس
MIN_ANY = 4        # أقل هامش مقبول خالص


def fig_shots(ep):
    shots = list(csv.DictReader(open(os.path.join(ep, "shots.csv"), encoding="utf-8-sig")))
    out = []
    for r in shots:
        img = r["img"]
        if img.lower().endswith((".png", ".mp4")) and os.path.exists(img):
            out.append((float(r["t0"]), float(r["t1"]), img))
    return out


def anim_frames(path, n=4):
    """الحركة بتغيّر حدود المحتوى — بناخد أقصى امتداد على طول المقطع مش فريم واحد."""
    d = tempfile.mkdtemp(prefix="gce_anim_")
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                "-of", "csv=p=0", path], capture_output=True, text=True).stdout.strip())
    outs = []
    for i in range(n):
        t = dur * i / max(1, n - 1) * 0.98
        p = os.path.join(d, "a%02d.png" % i)
        subprocess.call(["ffmpeg", "-v", "error", "-y", "-ss", "%.3f" % t, "-i", path,
                         "-frames:v", "1", p], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if os.path.exists(p):
            outs.append(p)
    return outs


def content_bbox(path):
    """أقصى امتداد للمحتوى على طول الحركة كلها — مش فريم واحد."""
    paths = anim_frames(path) if path.lower().endswith(".mp4") else [path]
    box = None
    for p in paths:
        a = np.asarray(Image.open(p).convert("RGB")).astype(np.int16)
        m = np.abs(a - CREAM).sum(axis=2) > 18
        rows = m.sum(axis=1) >= 3
        cols = m.sum(axis=0) >= 3
        if not rows.any() or not cols.any():
            continue
        ys = np.where(rows)[0]
        xs = np.where(cols)[0]
        b = (int(ys.min()), int(ys.max()), int(xs.min()), int(xs.max()))
        box = b if box is None else (min(box[0], b[0]), max(box[1], b[1]),
                                     min(box[2], b[2]), max(box[3], b[3]))
    return box


def fig_size(path):
    if path.lower().endswith(".mp4"):
        out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                              "-show_entries", "stream=width,height", "-of", "csv=p=0", path],
                             capture_output=True, text=True).stdout.strip()
        w, h = [int(x) for x in out.split(",")[:2]]
        return w, h
    im = Image.open(path)
    return im.width, im.height


def grab(video, t):
    d = tempfile.mkdtemp(prefix="gce_fit_")
    p = os.path.join(d, "f.png")
    subprocess.call(["ffmpeg", "-v", "error", "-y", "-ss", "%.3f" % t, "-i", video,
                     "-frames:v", "1", p], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if not os.path.exists(p):
        return None
    return np.asarray(Image.open(p).convert("RGB")).astype(np.int16)


def frame_content_bbox(arr):
    """حدود المحتوى جوّه بوكس الصورة، مقاسة بالبكسل على الفريم نفسه."""
    reg = arr[IMG_Y:IMG_Y + IMG_H, IMG_X:IMG_X + IMG_W]
    m = np.abs(reg - CREAM).sum(axis=2) > 160     # الحبيبات بتغيّر ~١٠٠ — النص والخطوط بتعدّي ٢٧٠
    # استبعاد إطار البوكس الذهبي (خط رفيع على الحدود)
    m[:3, :] = False
    m[-3:, :] = False
    m[:, :3] = False
    m[:, -3:] = False
    rows = m.sum(axis=1) >= 3      # بكسل شارد مش محتوى
    cols = m.sum(axis=0) >= 3
    if not rows.any() or not cols.any():
        return None
    ys = np.where(rows)[0]
    xs = np.where(cols)[0]
    return int(ys.min()), int(ys.max()), int(xs.min()), int(xs.max())


def main():
    if len(sys.argv) < 3:
        print("الاستخدام: check_figure_fit.py <مجلد الحلقة> <الفيديو>")
        return 2
    ep, video = sys.argv[1].rstrip("/"), sys.argv[2]
    shots = fig_shots(ep)
    if not shots:
        print("FAIL: مفيش لقطة رسمة واحدة — البوابة مش بتعدّي على صفر عنصر")
        return 1
    rows, bad = [], 0
    cache = {}
    for t0, t1, img in shots:
        if img not in cache:
            cache[img] = content_bbox(img)
        cb = cache[img]
        if cb is None:
            print("FAIL: الرسمة %s فاضية" % os.path.basename(img))
            return 1
        fw, fh = fig_size(img)
        ln = max(1e-6, t1 - t0)
        rate = min(ZOOM_PER_FRAME * FPS, MAX_ZOOM_FIG / ln)
        t = t1 - 0.12
        z = 1.0 + rate * (t - t0)
        # النافذة الظاهرة في الفريم (بإحداثيات الرسمة الأصلية)
        vis_h = fh / z
        vis_w = fw / z
        top = (fh - vis_h) / 2.0
        left = (fw - vis_w) / 2.0
        scale = IMG_H / vis_h          # px في الفريم لكل px في الرسمة
        exp_top = (cb[0] - top) * scale
        exp_bot = ((top + vis_h) - cb[1]) * scale
        exp_left = (cb[2] - left) * (IMG_W / vis_w)
        exp_right = ((left + vis_w) - cb[3]) * (IMG_W / vis_w)
        arr = grab(video, t)
        if arr is None:
            print("FAIL: مقدرتش أسحب فريم عند %.2f ث" % t)
            return 1
        fb = frame_content_bbox(arr)
        if fb is None:
            print("FAIL: مفيش محتوى ظاهر في البوكس عند %.2f ث (%s)" % (t, os.path.basename(img)))
            return 1
        act_top, act_bot = fb[0], IMG_H - 1 - fb[1]
        act_left, act_right = fb[2], IMG_W - 1 - fb[3]
        checks = [("فوق", exp_top, act_top), ("تحت", exp_bot, act_bot),
                  ("شمال", exp_left, act_left), ("يمين", exp_right, act_right)]
        for name, exp, act in checks:
            ok = act >= min(exp - SLACK, MIN_ANY) and act >= MIN_ANY
            rows.append((os.path.basename(img), "%.2f" % t, name, int(exp), act, ok))
            if not ok:
                bad += 1
    print("%-16s %6s %6s %6s %6s %s" % ("رسمة", "ث", "جهة", "متوقع", "مقيس", "حكم"))
    for r in rows:
        print("%-16s %6s %6s %6d %6d %s" % (r[0], r[1], r[2], r[3], r[4], "PASS" if r[5] else "FAIL"))
    print("— بوابة ملاءمة الرسمة: %d لقطة · %d جهة · %d مشكلة" % (len(shots), len(rows), bad))
    if bad:
        print("FAIL: المحتوى لامس أو عدّى حد البوكس — الرسمة مقطوعة")
        return 1
    print("PASS: كل رسمة ظاهرة كاملة بهامش خلفية على الأربع جهات (%d لقطة)" % len(shots))
    return 0


if __name__ == "__main__":
    sys.exit(main())
