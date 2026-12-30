#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""بوابة الهوك البصري: ٣ أحداث بصرية على الأقل في أول ٣ ثواني من الفيديو.

    python3 gates/check_hook_visual.py <video> [--secs 3] [--min 3]

الحدث = تغيّر كادر (قطع) أو تغيّر كارت/حركة كبيرة. القياس من الفيديو نفسه،
مش من beats.csv — عشان ما نصدّقش ملف بدل الصورة.
"""
import subprocess
import sys

import numpy as np

FPS = 10          # معدل أخذ العينات
DIFF_CUT = 18.0   # متوسط فرق البكسل (٠–٢٥٥) اللي بيتحسب قطع
DIFF_MOVE = 6.0   # تغيّر كبير من غير قطع (حركة/تغيير كارت)


def frames(video, secs):
    out = subprocess.run(
        ["ffmpeg", "-v", "error", "-t", str(secs), "-i", video,
         "-vf", "fps=%d,scale=270:480" % FPS, "-f", "rawvideo", "-pix_fmt", "gray", "-"],
        capture_output=True)
    raw = np.frombuffer(out.stdout, dtype=np.uint8)
    n = len(raw) // (270 * 480)
    return raw[:n * 270 * 480].reshape(n, 480, 270)


def caption_changes(video, secs=3.0, band=0.22):
    """تغيّر الكابشن لوحده (الشريط الأعلى) — حدث نصي مش حدث صورة."""
    f = frames(video, secs)
    if len(f) < 3:
        return 0
    h = int(f.shape[1] * band)
    n = 0
    for i in range(1, len(f)):
        d = float(np.abs(f[i][:h].astype(np.int16) - f[i - 1][:h].astype(np.int16)).mean())
        if d >= 4.0:
            n += 1
    return n


def events(video, secs=3.0):
    f = frames(video, secs)
    if len(f) < 3:
        return None, []
    ev = []
    for i in range(1, len(f)):
        d = float(np.abs(f[i].astype(np.int16) - f[i - 1].astype(np.int16)).mean())
        if d >= DIFF_CUT:
            ev.append((i / float(FPS), d, "cut"))
        elif d >= DIFF_MOVE:
            ev.append((i / float(FPS), d, "move"))
    # ندمج التغيّرات المتتابعة (نفس الحركة) في حدث واحد
    merged = []
    for t, d, k in ev:
        if merged and t - merged[-1][0] < 0.25:
            if d > merged[-1][1]:
                merged[-1] = (t, d, k)
            continue
        merged.append((t, d, k))
    return len(f), merged


def main():
    if len(sys.argv) < 2:
        print("FAIL: محتاج مسار الفيديو")
        return 2
    video = sys.argv[1]
    secs = float(sys.argv[sys.argv.index("--secs") + 1]) if "--secs" in sys.argv else 3.0
    need = int(sys.argv[sys.argv.index("--min") + 1]) if "--min" in sys.argv else 3
    n, ev = events(video, secs)
    if n is None:
        print("FAIL: الفيديو مش مقروء أو أقصر من اللازم — البوابة مش بتفحص حاجة")
        return 3
    cap = caption_changes(video, secs)
    print("-- %d فريم في %.1f ث · %d حدث بصري (قطع/حركة) · %d تغيّر كابشن" % (n, secs, len(ev), cap))
    for t, d, k in ev:
        print("   %.2f ث  %-4s فرق %.1f" % (t, k, d))
    if len(ev) < need:
        print("FAIL: %d حدث بصري في أول %.1f ث (المطلوب ≥%d) — الهوك ساكن" % (len(ev), secs, need))
        return 3
    print("PASS: %d حدث بصري في أول %.1f ث" % (len(ev), secs))
    return 0


if __name__ == "__main__":
    sys.exit(main())
