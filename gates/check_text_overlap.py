#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_text_overlap — ممنوع نص على نص، وممنوع نص يعدّي حد الكادر.

عيب ٢٩/١٢: التسميات كانت بتترسم فوق سطور الكابشن.
عيب ٣٠/١٢: (١) الكارت وصناديق النص بيعدّوا الحد العلوي والسفلي — البوابة كانت
بتقيس العرض بس. (٢) صناديق الافتتاحية كانت بتتكتب بـkind="opening" والبوابة
كانت بتقرا "cards" بس، فالعمر ما فحصتها — «٥٠ ألف كيلو» قعدت فوق «٩٬٣٧٤ كم/س».

المصدر: `fline/assets/<ep>/text_boxes.json` (الرندرر بيطلّعه):
    {"w":1920,"h":1080,"safe":115,"cards":[{gid,kind,text,size,box:[x0,y0,x1,y1]}, …]}

    python3 gates/check_text_overlap.py <ep>

rc=0 كل حاجة سليمة · rc=3 رفض (تراكب أو حد كادر أو صفر صناديق أو شكل بايظ)
rc=2 استخدام غلط · rc=1 خطأ في الأداة (مش رفض)
"""
import json
import os
import sys

from PIL import Image

INK_MIN = 0.34
PAD = 1
TOL = 2      # تسامح ٢ بكسل: قاعدة بتفشل على فرق بكسل بتعلّم الناس تتخطاها


def _inter(a, b, pad=PAD):
    return not (a[2] - pad <= b[0] or b[2] - pad <= a[0]
                or a[3] - pad <= b[1] or b[3] - pad <= a[1])


def _ink_ratio(png, box):
    try:
        im = Image.open(png).convert("L")
    except Exception:
        return None
    x0, y0, x1, y1 = [int(v) for v in box]
    x0, y0 = max(0, x0), max(0, y0)
    x1, y1 = min(im.width, x1), min(im.height, y1)
    if x1 <= x0 or y1 <= y0:
        return None
    crop = im.crop((x0, y0, x1, y1))
    hist = crop.histogram()
    total = sum(hist)
    if not total:
        return None
    bright = sum(hist[160:])
    return 1.0 - bright / float(total)


def main(argv):
    a = [x for x in argv[1:] if not x.startswith("-")]
    if not a:
        print("usage: check_text_overlap.py <ep>")
        return 2
    ep = a[0].rstrip("/")
    name = os.path.basename(ep)
    base = os.path.join("/workspace/gce", "fline", "assets", name)
    p = os.path.join(base, "text_boxes.json")
    if not os.path.exists(p):
        print("FAIL: مفيش text_boxes.json في %s — الرندرر ماطلّعش صناديق النص" % base)
        return 3
    try:
        d = json.load(open(p, encoding="utf-8"))
    except Exception as exc:
        print("FAIL: text_boxes.json مش مقروء (%s)" % exc)
        return 3
    if not isinstance(d, dict):
        print('FAIL: text_boxes.json شكله مش متوقع (%s) — المتوقع كائن فيه "cards"'
              % type(d).__name__)
        return 3
    boxes = d.get("cards") or []
    if not isinstance(boxes, list):
        print('FAIL: "cards" مش قائمة (%s)' % type(boxes).__name__)
        return 3
    if not boxes:
        print("FAIL: صفر صندوق نص — بوابة عدّت من غير ما تشوف حاجة")
        return 3
    # ٣) التغطية: عدد الصناديق لازم يوصل لعدد الكروت المعلنة في المانيفست.
    # صندوقين مش تغطية لحلقة فيها ١٧ كارت — بوابة على ٢ صندوق بتشهد زور.
    _declared = None
    _cf = os.path.join(base, "card_frames.json")
    _epd = os.path.join("/workspace/gce", "queue_v6", name)
    for _cand in (_cf, os.path.join(_epd, "card_frames.json")):
        if os.path.exists(_cand):
            try:
                _declared = len((json.load(open(_cand, encoding="utf-8")).get("cards") or {}))
            except Exception:
                _declared = None
            if _declared:
                break
    if not _declared:
        _bt = os.path.join(_epd, "beats.csv")
        if os.path.exists(_bt):
            import csv as _csv
            try:
                _declared = len({(r.get("gid") or "").strip()
                                 for r in _csv.DictReader(open(_bt, encoding="utf-8-sig"))
                                 if (r.get("gid") or "").strip()})
            except Exception:
                _declared = None
    if _declared and len(boxes) < _declared:
        print("FAIL: تغطية ناقصة — %d صندوق مقابل %d كارت معلن في المانيفست. "
              "الصناديق الناقصة بتخلي فحص التراكب أعمى عن باقي الحلقة."
              % (len(boxes), _declared))
        return 3
    W = int(d.get("w") or 1920)
    H = int(d.get("h") or 1080)
    SAFE = int(d.get("safe") or round(0.06 * W))

    bad = []
    # ١) حدود الكادر — أفقي ورأسي
    for b in boxes:
        box = b.get("box")
        if not box or len(box) != 4:
            bad.append("صندوق بايظ %s: %r" % (b.get("gid"), box))
            continue
        x0, y0, x1, y1 = [int(v) for v in box]
        where = "%s/%s «%s»" % (b.get("kind"), b.get("gid"), (b.get("text") or "")[:24])
        if x0 < SAFE - TOL or x1 > W - SAFE + TOL:
            bad.append("حد أفقي: %s صندوقه %r · المسموح %d..%d" % (where, box, SAFE, W - SAFE))
        if y0 < SAFE - TOL or y1 > H - SAFE + TOL:
            bad.append("حد رأسي: %s صندوقه %r · المسموح %d..%d" % (where, box, SAFE, H - SAFE))

    # ٢) تراكب أي نصين — جوّه الفريم الواحد بس (صناديق فريمات مختلفة عمرها ما تتقابل)
    byframe = {}
    for b in boxes:
        byframe.setdefault(b.get("frame") or b.get("gid") or "?", []).append(b)
    for fr, lst in sorted(byframe.items()):
        for i in range(len(lst)):
            for j in range(i + 1, len(lst)):
                bi, bj = lst[i], lst[j]
                if not (bi.get("box") and bj.get("box")):
                    continue
                if _inter(bi["box"], bj["box"]):
                    bad.append("تراكب في فريم %s: %s/%s «%s» × %s/%s «%s»"
                               % (fr, bi.get("kind"), bi.get("gid"),
                                  (bi.get("text") or "")[:18], bj.get("kind"),
                                  bj.get("gid"), (bj.get("text") or "")[:18]))

    # ٣) حبر النص في صندوقه (نسختين متراكبتين)
    png = os.path.join(base, "frame.png")
    if os.path.exists(png):
        for b in boxes:
            r = _ink_ratio(png, b.get("box") or [0, 0, 0, 0])
            if r is not None and r > INK_MIN:
                bad.append("حبر زيادة في %s/%s: %.2f > %.2f"
                           % (b.get("kind"), b.get("gid"), r, INK_MIN))

    if bad:
        print("FAIL: %d مشكلة — الرندر مرفوض" % len(bad))
        for x in bad[:40]:
            print("  - %s" % x)
        return 3
    print("PASS: %d صندوق · حدود %dx%d · هامش %d · مفيش تراكب ومفيش تعدية"
          % (len(boxes), W, H, SAFE))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
