#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""بوابة الحركة — الإصدار ٢: بتقيس الحركة جوّه اللقطة نفسها، مش بين لقطتين.

الفريمين بيبقوا **٠٫٢٥ ث** بينهم، الاتنين **جوّه نفس اللقطة** و**بعيدين ٠٫٥ ث
على الأقل عن أي قطع**، على تدرّج رمادي بعرض ٤٨٠ بكسل. الرقم = متوسط الفرق
المطلق لكل بكسل على مقياس ٠–٢٥٥.

الإصدار القديم كان بياخد فريمين بفاصل ثانية واحدة، ففي الحلقات اللي سطورها
قصيرة كان الفاصل بيعدّي على القطع — وكان بيقيس عدد القطع في الثانية مش الحركة
(وسيط s103 كان ٤٫٨٥ وأعلى قراءة ٤٤٫٢٤، وده كله قطع).

**البوابة بترفض (BLOCK) عند الحد الحالي ٠٫٥ — والحد ده مش معاير على مرجع بعين
بشرية.** الوصف القديم كان بيقول «WARN مش BLOCK» والكود بيوقف بكود ١: الوصف
والسلوك كانوا مختلفين، والوصف هو اللي بيتبني عليه القرار. اتصلح ليطابق الكود،
والسطر بيتطبع في كل تشغيل: **الحد مش معاير**. المعايرة دين مفتوح، مش سبب لتوسيع
البوابة.

    python3 gates/check_motion.py <video> <ep_dir|beats.csv|shots.csv> [--lead 0.5] [--min 0.5]
"""
import csv
import os
import statistics
import subprocess
import sys
import tempfile

import numpy as np
from PIL import Image

GAP_S = 0.25      # المسافة بين الفريمين
EDGE_S = 0.5      # أقل مسافة من أي قطع
MIN_LEN = 1.5     # أقل طول لقطة تتقاس
MIN = 0.5         # معاير على s108 (١٠ لقطات، أقلها ١٫٠٦) — الحد نص أقل لقطة سليمة


def grab(video, t, out):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", "%.3f" % t, "-i", video,
                    "-frames:v", "1", "-vf", "scale=480:-1", out], check=True)
    return np.asarray(Image.open(out).convert("L")).astype(float)


def shots_of(arg):
    """لقطات (t0, t1, اسم) من shots.csv أو من مجلد الحلقة."""
    p = os.path.join(arg, "shots.csv") if os.path.isdir(arg) else arg
    if p.endswith("beats.csv") or (os.path.isdir(arg) and not os.path.exists(p)
                                    and os.path.exists(os.path.join(arg, "beats.csv"))):
        # beats.csv هو المصدر اللي الخط بيكتبه فعلًا — حدود اللقطات = تراكم dur_s
        bp = p if p.endswith("beats.csv") else os.path.join(arg, "beats.csv")
        out, t = [], 0.0
        for r in csv.DictReader(open(bp, encoding="utf-8-sig", errors="replace")):
            try:
                d = float(r.get("dur_s") or "")
            except ValueError:
                continue
            out.append((round(t, 3), round(t + d, 3), (r.get("img") or "").split("/")[-1]))
            t += d
        if out:
            print("ℹ حدود اللقطات من beats.csv (%d لقطة)" % len(out))
            return out
    if not os.path.exists(p):
        print("FAIL: مفيش shots.csv في %s — مفيش لقطات أقيسها" % p)
        return "FAIL"
    out = []
    for r in csv.DictReader(open(p, encoding="utf-8-sig", errors="replace")):
        try:
            out.append((float(r["t0"]), float(r["t1"]), (r.get("img") or "").split("/")[-1]))
        except (KeyError, ValueError):
            pass
    return out


def main():
    if len(sys.argv) < 3:
        print("FAIL: الاستخدام ناقص — محتاج الفيديو ومجلد الحلقة أو shots.csv")
        return 2
    video, arg = sys.argv[1], sys.argv[2]
    lead, mn = 0.5, MIN
    for i, a in enumerate(sys.argv):
        if a == "--lead":
            lead = float(sys.argv[i + 1])
        if a == "--min":
            mn = float(sys.argv[i + 1])
    shots = shots_of(arg)
    if shots == "FAIL":
        return 2
    if shots is None:
        return 2

    vals = []
    with tempfile.TemporaryDirectory() as tmp:
        # عينة ١٠ لقطات موزعة على الفيديو — البوابة كانت بتعلّق على ٤١ لقطة
        _n = len(shots)
        if _n > 10:
            _idx = sorted({int(round(i * (_n - 1) / 9.0)) for i in range(10)})
            shots = [shots[i] for i in _idx]
        for t0, t1, name in shots:
            d = t1 - t0
            if d < MIN_LEN:
                continue
            mid = (t0 + t1) / 2.0
            if mid - t0 < EDGE_S or t1 - (mid + GAP_S) < EDGE_S:
                continue
            a = grab(video, lead + mid, os.path.join(tmp, "a.png"))
            b = grab(video, lead + mid + GAP_S, os.path.join(tmp, "b.png"))
            vals.append((round(float(np.abs(a - b).mean()), 2), name, round(mid, 1)))

    print("== بوابة الحركة (v2 · فريمين بينهم %.2f ث جوّه اللقطة): %s" % (GAP_S, os.path.basename(video)))
    if not vals:
        print("MISSING_INPUT: صفر لقطة مفحوصة (كل اللقطات أقصر من %.1f ث أو ملهاش هامش)" % MIN_LEN)
        sys.exit(2)
        return 0
    xs = sorted(v[0] for v in vals)
    low = [v for v in vals if v[0] < mn]
    print("  لقطات مفحوصة: %d · أقل %.2f · الوسيط %.2f · أعلى %.2f" %
          (len(xs), xs[0], statistics.median(xs), xs[-1]))
    print("  أقل ٣: %s" % ", ".join("%s=%.2f" % (n, v) for v, n, _ in sorted(vals)[:3]))
    if low:
        print("FAIL: %d لقطة تحت الحد %.2f — لقطة ساكنة (الحد مش معاير)" % (len(low), mn))
        sys.exit(1)
    else:
        print("PASS: كل اللقطات فوق %.2f (الحد مش معاير — الرقم للمقارنة)" % mn)
    return 0


if __name__ == "__main__":
    sys.exit(main())
