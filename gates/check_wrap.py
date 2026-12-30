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

MAX_LINES = 4
PREP = {"مع", "في", "عند", "على", "من", "إلى", "الى", "عن", "حتى", "بين"}


def main():
    a = sys.argv[1:]
    if not a:
        print("الاستخدام: check_wrap.py <ep>")
        return 2
    ep = a[0].rstrip("/")
    name = os.path.basename(ep)
    p = os.path.join("/workspace/gce/fline/assets", name, "text_boxes.json")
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
