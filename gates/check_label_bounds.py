# -*- coding: utf-8 -*-
"""check_label_bounds — كل تسمية في رسمة: مش واقعة على عنصر، بعيدة عن الحرف، وتباينها كفاية.

بيقرا `queue_v6/<ep>/figures_boxes.json` (بيتولّد من figbox.py وقت الرسم):
  {"canvas":[w,h], "texts":[{s,box,fill}], "rects":[{box,fill,kind}]}

بيفشل على:
  * تقاطع تسمية مع أي مستطيل تاني (بلا معنى: النص فوق عنصر تاني)
  * تسمية أقرب من ٢٠ بكسل من حرف الكارت
  * تباين أقل من ٤٫٥:١ مع اللي تحتها

صفر تسمية = FAIL مش PASS.
"""
import json
import os
import sys

MARGIN = 20
MIN_CONTRAST = 4.5
CREAM = [246, 240, 231]      # خلفية الكارت الافتراضية


def _lum(c):
    def f(v):
        v = v / 255.0
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * f(c[0]) + 0.7152 * f(c[1]) + 0.0722 * f(c[2])


def contrast(a, b):
    la, lb = _lum(a), _lum(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def inter(a, b):
    x0, y0 = max(a[0], b[0]), max(a[1], b[1])
    x1, y1 = min(a[2], b[2]), min(a[3], b[3])
    return max(0.0, x1 - x0) * max(0.0, y1 - y0)


def main():
    a = sys.argv[1:]
    if not a:
        print("الاستخدام: check_label_bounds.py <ep>")
        return 2
    ep = a[0].rstrip("/")
    p = os.path.join(ep, "figures_boxes.json")
    if not os.path.exists(p):
        print("MISSING_INPUT: figures_boxes.json مش موجود في %s" % ep)
        return 2
    d = json.load(open(p, encoding="utf-8"))
    W, H = d.get("canvas") or [0, 0]
    texts, rects = d.get("texts") or [], d.get("rects") or []
    if not texts:
        print("FAIL: صفر تسمية في figures_boxes.json — مش PASS")
        return 3
    bad = []
    for t in texts:
        box = t["box"]
        fill = t.get("fill") or [0, 0, 0]
        for r in rects:
            if inter(box, r["box"]) > 0:
                bad.append("«%s» واقعة على %s" % (t["s"], r.get("kind") or "عنصر"))
        if box[0] < MARGIN or box[1] < MARGIN or box[2] > W - MARGIN or box[3] > H - MARGIN:
            bad.append("«%s» قريبة من حرف الكارت (%.0f,%.0f,%.0f,%.0f)" % (t["s"], *box))
        under = CREAM
        for r in rects:
            if inter(box, r["box"]) > 0 and r.get("fill"):
                under = r["fill"]
        cr = contrast(fill, under)
        if cr < MIN_CONTRAST:
            bad.append("«%s» تباين %.2f:1 (الحد %.1f)" % (t["s"], cr, MIN_CONTRAST))
    print("== بوابة حدود التسميات: %s — %d تسمية · %d عنصر" % (os.path.basename(ep), len(texts), len(rects)))
    if bad:
        for b in bad[:10]:
            print("  FAIL %s" % b)
        print("FAIL: %d مخالفة" % len(bad))
        return 3
    print("PASS: كل تسمية على خلفية نضيفة · جوه الإطار · تباين كفاية")
    return 0


if __name__ == "__main__":
    sys.exit(main())
