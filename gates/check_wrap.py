#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""بوابة تقسيم الكابشن — قرار الأب ٢٩/١٢.

التقسيم بالعرض لوحده بيكسر الجملة في مكان غلط: كلمة «عند» لوحدها في سطر، أو
«غير / مع الإصلاح» على سطرين. البوابة بتقرا صناديق النص اللي الرندرر بيطلّعها
(`fline/assets/<ep>/text_boxes.json`) وبتفشل على:
  - كارت فيه أكتر من ٤ سطور
  - سطر فيه كلمة واحدة
  - سطر بيبدأ بحرف جر (مع · في · عند · على · من · إلى · عن · حتى · بين · لـ)

    python3 gates/check_wrap.py <ep>
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from read_lines import read_lines as _rl, read_texts as _rt  # noqa: E402

MAX_LINES = 4
PREP = {"مع", "في", "عند", "على", "من", "إلى", "الى", "عن", "حتى", "بين"}


import sys as _sys_asset
_sys_asset.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
from srclines import find_asset  # noqa: E402
REPO = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
def main():
    a = sys.argv[1:]
    if not a:
        print("الاستخدام: check_wrap.py <ep>")
        return 2
    ep = a[0].rstrip("/")
    name = os.path.basename(ep)
    p = find_asset(ep, "text_boxes.json") or os.path.join(REPO, "fline", "assets", name, "text_boxes.json")
    if not os.path.exists(p):
        print("FAIL: مفيش text_boxes.json لـ%s — صفر كارت مفحوص مش PASS" % name)
        return 3
    cards = (json.load(open(p, encoding="utf-8")).get("cards") or [])
    caps = {}
    for b in cards:
        if b.get("kind") != "cap":
            continue
        caps.setdefault(b.get("gid") or "?", []).append((b.get("text") or "").strip())
    if not caps:
        print("FAIL: مفيش كابشن في text_boxes.json — صفر كارت مفحوص مش PASS")
        return 3
    # مسار الكلمة-بكلمة: الصندوق = مقطع كلمة أو كلمتين بيظهر لحظة، مش سطر نهائي.
    # قواعد السطر (كلمة يتيمة · بداية بحرف جر) بتتطبق على **السطر** من lines_vo.txt،
    # مش على المقطع. إلغاء القواعد كان هيبقى أسوأ من الفشل.
    _raw = json.load(open(p, encoding="utf-8")).get("cards") or []
    if _raw and all(b.get("t0") is not None for b in _raw):
        _ln, _src, _e = _rl(ep)
        if not _ln:
            print("FAIL: مفيش نص للحلقة %s في أي ملف (lines_vo · lines · script · beats) "
                  "— قواعد السطر مش متقاسة" % name)
            return 3
        bad = []
        _n = 0
        for i, ln in enumerate(_ln, 1):
            _n += 1
            ws = ln.split()
            if len(ws) == 1:
                bad.append("سطر %d بكلمة واحدة «%s»" % (i, ln))
            elif ws and (ws[0] in PREP or ws[0].startswith("لـ")):
                bad.append("سطر %d يبدأ بحرف جر «%s»" % (i, ln[:40]))
        print("== بوابة تقسيم الكابشن: %s — مسار كلمة-بكلمة · %d سطر من lines_vo" % (name, _n))
        if bad:
            for b in bad[:12]:
                print("  FAIL %s" % b)
            print("FAIL: %d مخالفة تقسيم" % len(bad))
            return 3
        print("PASS: كل سطر سليم — الكلمة الواحدة مسموحة كمقطع، وقاعدة حرف الجر على السطر")
        return 0
    bad = []
    for gid, lines in caps.items():
        lines = [l for l in lines if l]
        if len(lines) > MAX_LINES:
            bad.append("%s: %d سطور (الحد %d)" % (gid, len(lines), MAX_LINES))
        for l in lines:
            ws = l.split()
            if len(ws) == 1:
                bad.append("%s: سطر بكلمة واحدة «%s»" % (gid, l))
            elif ws and (ws[0] in PREP or ws[0].startswith("لـ")):
                bad.append("%s: سطر يبدأ بحرف جر «%s»" % (gid, l))
    print("== بوابة تقسيم الكابشن: %s — %d كارت" % (name, len(caps)))
    if bad:
        for b in bad[:12]:
            print("  FAIL %s" % b)
        print("FAIL: %d مخالفة تقسيم" % len(bad))
        return 3
    print("PASS: كل كارت ≤ %d سطور · مفيش كلمة يتيمة · مفيش سطر يبدأ بحرف جر" % MAX_LINES)
    return 0


if __name__ == "__main__":
    sys.exit(main())
