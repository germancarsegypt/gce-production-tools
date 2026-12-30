#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""بوابة ترتيب الأرقام — بالبكسل، على الفريم المسحوب من الماستر.

    python3 gates/check_digit_order.py <ep> <video>

ليه: بوابة تقارن النص بالنص مش بتشوف رقم اترسم مقلوب. البوابة دي بترسم قالب
للنص المتوقع وقوالب للرقم وهو مقلوب، وتقارن الاتنين بالفريم. لو المقلوب أقرب
من الصح → FAIL. ولو الرقم مش ظاهر خالص → FAIL.

صفر رقم = FAIL (مش PASS).
"""
import csv
import os
import subprocess
import sys
import tempfile

from PIL import Image, ImageDraw, ImageFont
import numpy as np

FB = "/workspace/gce/fonts/Cairo-Bold.ttf"
W, H = 1080, 1920
FPS = 25
LABEL_X, LABEL_YS = 60, (1630, 1720, 1810)
LEAD, GAP, TAIL = 0.4, 0.6, 0.4
AR = "٠١٢٣٤٥٦٧٨٩"


def timeline(ep):
    beats = list(csv.DictReader(open(os.path.join(ep, "beats.csv"), encoding="utf-8-sig")))
    for b in beats:
        b["dur_s"] = float(b["dur_s"])
    t, out = 0.0, {}
    for i, b in enumerate(beats):
        g = float(b.get("gap_after") or GAP)
        ln = b["dur_s"] + (TAIL if i == len(beats) - 1 else g) + (LEAD if i == 0 else 0.0)
        out[int(b["line"])] = (t, ln, b)
        t += ln
    return out


def mask(img, thr=170):
    a = np.asarray(img.convert("RGB")).astype(np.int16)
    return a.min(axis=2) > thr


def iou(a, b):
    u = (a | b).sum()
    return float((a & b).sum()) / u if u else 0.0


def template(text, size=46):
    can = Image.new("RGB", (W, 90), (0, 0, 0))
    d = ImageDraw.Draw(can)
    d.text((LABEL_X, 45), text, font=ImageFont.truetype(FB, size), fill=(255, 255, 255), anchor="lm")
    return mask(can)


def reversed_number_in(text, num):
    """يرجع النص ورقم الرقم مقلوب جوّاه (لو الرقم موجود)."""
    if num not in text:
        return None
    digits = [c for c in num if c in AR]
    if len(digits) < 2 or digits == digits[::-1]:
        return None
    rev = "".join(digits[::-1])
    return text.replace(num, rev, 1)


def main():
    if len(sys.argv) < 3:
        print("الاستخدام: check_digit_order.py <ep> <video>")
        sys.exit(2)
    ep, video = sys.argv[1].rstrip("/"), sys.argv[2]
    tl = timeline(ep)
    nums = list(csv.DictReader(open(os.path.join(ep, "numbers.csv"), encoding="utf-8-sig")))
    if not nums:
        print("== بوابة ترتيب الأرقام: FAIL — صفر رقم في numbers.csv")
        sys.exit(1)
    tmp = tempfile.mkdtemp(prefix="digits_")
    bad, ok, skipped = [], 0, 0
    for r in nums:
        try:
            line = int(r["line"])
        except ValueError:
            continue
        num = (r.get("number") or "").strip()
        if line not in tl or not num:
            bad.append("سطر %s: مش في beats" % r.get("line"))
            continue
        st, ln, b = tl[line]
        ts = st + min(ln * 0.72, ln - 0.12)
        png = os.path.join(tmp, "L%02d_%s.png" % (line, num))
        subprocess.call(["ffmpeg", "-v", "error", "-y", "-ss", "%.3f" % ts, "-i", video,
                         "-frames:v", "1", png], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if not os.path.exists(png):
            bad.append("سطر %d: فشل سحب فريم عند %.2f ث" % (line, ts))
            continue
        img = Image.open(png)
        best = None
        for i in range(3):
            lab = (b.get("l%d" % (i + 1)) or "").strip()
            if not lab:
                continue
            band = img.crop((0, LABEL_YS[i] - 45, W, LABEL_YS[i] + 45))
            fm = mask(band)
            if fm.sum() < 50:
                continue
            s_ok = iou(template(lab), fm)
            rev = reversed_number_in(lab, num)
            s_rev = iou(template(rev), fm) if rev else -1.0
            if best is None or s_ok > best[1]:
                best = (i, s_ok, s_rev, lab)
        if best is None:
            bad.append("سطر %d: الرقم %s مش ظاهر على أي تسمية" % (line, num))
            continue
        i, s_ok, s_rev, lab = best
        if s_ok < 0.60:
            bad.append("سطر %d: «%s» تطابق ضعيف (%.2f) — الرقم مش مقروء" % (line, lab, s_ok))
        elif s_rev >= 0 and s_rev >= s_ok - 0.03:
            bad.append("سطر %d: «%s» — القالب المقلوب قريب من الصح (%.2f مقابل %.2f)"
                       % (line, lab, s_rev, s_ok))
        elif s_rev < 0:
            skipped += 1
            ok += 1
        else:
            ok += 1
        print("   سطر %-3d %-14s صف%d  صح %.2f  مقلوب %.2f" % (line, num, i + 1, s_ok, s_rev))
    total = len(nums)
    print("== بوابة ترتيب الأرقام: %s — %d رقم · سليم %d · مشكلة %d · من غير مقارنة عكس %d"
          % (os.path.basename(ep), total, ok, len(bad), skipped))
    if bad:
        for x in bad:
            print("   -", x)
        sys.exit(1)
    print("-- PASS: كل رقم ظاهر بترتيب خاناته الصح")


if __name__ == "__main__":
    main()
