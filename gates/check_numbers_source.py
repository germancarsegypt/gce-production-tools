#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""بوابة مصدر الأرقام: كل رقم على أي كارت لازم له سطر في sources.txt بتاع حلقته.

    python3 gates/check_numbers_source.py <ep> [--strict]
"""
import csv
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from check_card_line import to_latin  # noqa: E402


def main():
    ep = sys.argv[1].rstrip("/")
    strict = "--strict" in sys.argv
    name = os.path.basename(ep)
    src = "/workspace/gce/fline/%s/sources.txt" % name
    np_ = os.path.join(ep, "numbers.csv")
    if not os.path.exists(np_):
        print("-- FAIL: مفيش numbers.csv — البوابة مش ممكن تشتغل")
        sys.exit(3)
    if not os.path.exists(src):
        print("-- FAIL: مفيش sources.txt لـ%s" % name)
        sys.exit(3)
    import sys as _s, os as _o
    _s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__)))
    from srclines import source_text as _st
    _lines = __import__("srclines").source_lines(src)
    if not _lines:
        print("-- FAIL: %s كله تعليقات — صفر سطر مصدر. الملف الشكله موجود وهو فاضي مش سند" % src)
        sys.exit(3)
    text = to_latin(_st(src))
    bad, n = [], 0
    for r in csv.DictReader(open(np_, encoding="utf-8-sig")):
        val = to_latin((r.get("value") or r.get("number") or "").strip())
        if not val:
            continue
        n += 1
        # تحويل مسجّل: الرقم المعروض مش موجود في المصدر بالضرورة — اللي لازم يكون
        # موجود هو الرقم الأصلي بوحدته الأصلية (converted_from). التحويل حساب، مش ادعاء جديد.
        _conv = (r.get("converted_from") or "").strip()
        if _conv:
            _m = re.match(r"\s*([0-9]+(?:\.[0-9]+)?)", _conv)
            if not _m:
                bad.append("سطر %s: converted_from مش مقروء «%s»" % (r.get("line"), _conv))
                continue
            _orig = _m.group(1)
            _hit = any(re.search(r"(?<![\d])" + re.escape(c).replace("\.", "[.,]") + r"(?![\d])", text)
                       for c in (_orig, _orig.replace(".", "")))
            if not _hit:
                bad.append("سطر %s: %s (محوّل من %s) — الرقم الأصلي مش في sources.txt"
                           % (r.get("line"), val, _conv))
            continue
        cands = [val, val.replace(".", ""), val.rstrip("0").rstrip(".")]
        # صيغة بفواصل آلاف اختيارية: 3.704 / 3,704 / 3704
        if val.isdigit() and len(val) > 3:
            cands.append("[.,]?".join(val))
        hit = False
        for c in cands:
            if not c:
                continue
            pat = c if "[.,]?" in c else re.escape(c).replace("\.", "[.,]")
            if re.search(r"(?<![\d])" + pat + r"(?![\d])", text):
                hit = True
                break
        if not hit:
            bad.append("سطر %s: %s %s — %s" % (r.get("line"), val, r.get("unit") or "",
                                                (r.get("source") or "")[:50]))
    print("== بوابة مصدر الأرقام: %s — %d رقم" % (name, n))
    if bad:
        print("-- %d رقم بلا سطر في المصدر:" % len(bad))
        for b in bad:
            print("   -", b)
        sys.exit(3)
    else:
        print("-- PASS: كل رقم له سطر في sources.txt")


if __name__ == "__main__":
    main()
