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
import subprocess
import os
import sys

from PIL import Image

INK_MIN = 0.34
PAD = 1
TOL = 2      # تسامح ٢ بكسل: قاعدة بتفشل على فرق بكسل بتعلّم الناس تتخطاها


import sys as _sys_asset
_sys_asset.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
from srclines import find_asset  # noqa: E402
REPO = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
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
    base = os.path.join(REPO, "fline", "assets", name)
    p = find_asset(ep, "text_boxes.json") or os.path.join(base, "text_boxes.json")
    base = os.path.dirname(p)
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
    _cf = find_asset(ep, "card_frames.json") or os.path.join(base, "card_frames.json")
    _epd = os.path.join(REPO, "queue_v6", name)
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
    # المقاس من الفيديو نفسه مش من اللي الملف بيدّعيه.
    # الملف كان بيقول 1920x1080 على شورت 1080x1920، فالحدود اتقاست بالعرض
    # والبوابة عدّت كل شورت كدب. البوابة اللي بتقرا مقاس مش من الملف اللي بتقيسه مش بوابة.
    _vid = None
    for _x in a[1:]:
        if os.path.exists(_x) and _x.lower().endswith((".mp4", ".mov", ".mkv")):
            _vid = _x
            break
    if not _vid:
        print("FAIL (تعذّر القياس): مفيش فيديو في الوسائط — مقاس الكادر مش متقاس. "
              "البوابة بتاخد <ep> <video>.")
        return 3
    _r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                         "-show_entries", "stream=width,height", "-of", "csv=p=0", _vid],
                        capture_output=True, text=True)
    try:
        _w, _h = [int(x) for x in _r.stdout.strip().split(",")[:2]]
    except Exception:
        print("FAIL (تعذّر القياس): مش قادر أقرا مقاس الفيديو %s (%r)" % (_vid, _r.stdout))
        return 3
    _dw, _dh = d.get("w"), d.get("h")
    if _dw and _dh and (int(_dw) != _w or int(_dh) != _h):
        print("FAIL: الصناديق متولّدة على %dx%d والفيديو %dx%d — الملف من رندر تاني، "
              "والقياس كله كان على مقاس غلط." % (int(_dw), int(_dh), _w, _h))
        return 3
    W, H = _w, _h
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
    # أي صندوق من غير "frame" بيبقى مجموعته لوحده، يعني مقارنته بنفسه وبتعدّي
    # دايماً. يعني التراكب مش بيتقاس خالص — والبوابة كانت بتقول PASS.
    # القياس المتعذّر ما يبقاش PASS: بنرفض ونقول الملف محتاج يتولّد من جديد.
    _noframe = sum(1 for b in boxes if not b.get("frame"))
    from_gid = "--frame-from-gid" in argv
    if _noframe and not from_gid:
        print("FAIL (تعذّر القياس): %d من %d صندوق من غير مفتاح frame — "
              "التراكب مش متقاس. text_boxes.json ده قديم، لازم يتولّد من الرندرر الحالي."
              % (_noframe, len(boxes)))
        return 3
    if _noframe and from_gid:
        # ملفات قديمة: الـgid نفسه هو رقم الفريم (c01, c02 …) وشايل أكتر من صندوق.
        # بنقول ده صريح في الخرج، وبنعتمد على عدّاد الأزواج تحت: صفر زوج = FAIL.
        print("ملاحظة: %d من %d صندوق بلا frame — التجميع من الـgid (--frame-from-gid)"
              % (_noframe, len(boxes)))
    # التجميع بالزمن لو الصناديق معاها t0/t1: صندوقين بيتراكبوا لو ظهروا في نفس
    # اللحظة. مفتاح الفريم اسم رمزي، والكابشن الكلمة-بكلمة كل مقطع ليه مفتاح
    # لوحده — فالتجميع بالمفتاح كان بيخلي البوابة تقارن صفر زوج وتعدّي بلا قياس.
    _timed = all(b.get("t0") is not None and b.get("t1") is not None for b in boxes)
    byframe = {}
    if _timed:
        for i, b in enumerate(boxes):
            byframe[i] = [b]
        pairs = 0
        for i in range(len(boxes)):
            for j in range(i + 1, len(boxes)):
                bi, bj = boxes[i], boxes[j]
                if float(bi["t1"]) <= float(bj["t0"]) or float(bj["t1"]) <= float(bi["t0"]):
                    continue
                if not (bi.get("box") and bj.get("box")):
                    continue
                pairs += 1
                if _inter(bi["box"], bj["box"]):
                    bad.append("تراكب في الزمن %.2f–%.2f: %s/%s «%s» × %s/%s «%s»"
                               % (max(float(bi["t0"]), float(bj["t0"])),
                                  min(float(bi["t1"]), float(bj["t1"])),
                                  bi.get("kind"), bi.get("gid"), (bi.get("text") or "")[:18],
                                  bj.get("kind"), bj.get("gid"), (bj.get("text") or "")[:18]))
        byframe = {}
    else:
        for b in boxes:
            fr = b.get("frame") or (b.get("gid") if from_gid else None)
            byframe.setdefault(fr, []).append(b)
        pairs = 0
    for fr, lst in sorted(byframe.items()):
        for i in range(len(lst)):
            for j in range(i + 1, len(lst)):
                bi, bj = lst[i], lst[j]
                if not (bi.get("box") and bj.get("box")):
                    continue
                pairs += 1
                if _inter(bi["box"], bj["box"]):
                    bad.append("تراكب في فريم %s: %s/%s «%s» × %s/%s «%s»"
                               % (fr, bi.get("kind"), bi.get("gid"),
                                  (bi.get("text") or "")[:18], bj.get("kind"),
                                  bj.get("gid"), (bj.get("text") or "")[:18]))

    # ٣) حبر النص في صندوقه (نسختين متراكبتين)
    png = find_asset(ep, "frame.png") or os.path.join(base, "frame.png")
    if os.path.exists(png):
        for b in boxes:
            r = _ink_ratio(png, b.get("box") or [0, 0, 0, 0])
            if r is not None and r > INK_MIN:
                bad.append("حبر زيادة في %s/%s: %.2f > %.2f"
                           % (b.get("kind"), b.get("gid"), r, INK_MIN))

    if pairs == 0:
        if _timed:
            # صفر زوج مش معناه صفر قياس: معناها إن مفيش صندوقين بيظهروا في نفس
            # اللحظة. ده تأكيد مختلف (وأضعف) — بنقوله بصراحة بدل ما نسميه PASS،
            # وبنقيسه: لو أي صندوقين اتقاطعوا في الزمن كان pairs بقى > 0.
            print("PASS_SINGLE_TRACK: %d صندوق · مفيش صندوقين على الشاشة في نفس اللحظة "
                  "(مسارات الكابشن واحد ورا التاني) — التراكب مستحيل بالبناء، والقياس "
                  "الوحيد الممكن هو ده." % len(boxes))
            return 0
        print("FAIL (تعذّر القياس): صفر زوج نص اتقارن — كل صندوق عدّى لوحده. "
              "بوابة عدّت من غير ما تقيس حاجة.")
        return 3
    if bad:
        print("FAIL: %d مشكلة — الرندر مرفوض" % len(bad))
        for x in bad[:40]:
            print("  - %s" % x)
        return 3
    # الاسم مقصود: البوابة دي بتقيس الحدود والتراكب من صناديق الرندرر، ومابتشهدش
    # إن الكلام مقروء ولا إنه مش تحت واجهة تيك توك. PASS بيوهم بشهادة كاملة.
    print("PASS_DIMENSIONS_ONLY: %d صندوق · %d زوج اتقارن · حدود %dx%d · هامش %d · "
          "مفيش تراكب ومفيش تعدية (ده مش شهادة قراءة — العين لسه مطلوبة)"
          % (len(boxes), pairs, W, H, SAFE))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
