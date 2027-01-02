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
from read_lines import read_lines as _rl, read_texts as _rt  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from check_card_line import to_latin  # noqa: E402


def main():
    ep = sys.argv[1].rstrip("/")
    strict = "--strict" in sys.argv
    name = os.path.basename(ep)
    ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    src = os.path.join(ROOT, "fline", name, "sources.txt")
    if not os.path.exists(src):
        src = os.path.join("fline", name, "sources.txt")
    # --sources: مصدر الأرقام يتحدد من بره عشان الاختبار يقدر يغذي البوابة بسطر
    # مصدر حقيقي من غير ما يكتب في شجرة الريبو. الافتراضي زي ما هو.
    if "--sources" in sys.argv:
        _i = sys.argv.index("--sources")
        if _i + 1 < len(sys.argv):
            src = sys.argv[_i + 1]
    np_ = os.path.join(ep, "numbers.csv")
    if not os.path.exists(np_):
        print("COULD NOT RUN: مفيش numbers.csv — البوابة مش ممكن تشتغل")
        sys.exit(3)
    if not os.path.exists(src):
        print("COULD NOT RUN: مفيش sources.txt لـ%s — البوابة مش شايفة حاجة تقيسها" % name)
        sys.exit(3)
    import sys as _s, os as _o
    _s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__)))
    from srclines import source_text as _st
    _lines = __import__("srclines").source_lines(src)
    if not _lines:
        print("-- FAIL: %s كله تعليقات — صفر سطر مصدر. الملف الشكله موجود وهو فاضي مش سند" % src)
        sys.exit(3)
    text = to_latin(_st(src))
    # رقم بيوصف **بنية الحلقة** (تلات حلول · أربع شروط) مش رقم عن العالم:
    # مفيش مصدر خارجي يعدّ بدالك. بيتحقق إنه مطابق لعدّ السطر نفسه، ويطلع WARN
    # بالعدّ — مش FAIL (قرار الأب ٣١/١٢). صيغة الصف: kind=structure.
    _script = os.path.join(ROOT, "fline", name, "script.txt")
    _lines = {}
    if os.path.exists(_script):
        for _l in open(_script, encoding="utf-8"):
            _p = _l.strip().split("|")
            if len(_p) >= 3 and _p[0].strip().isdigit():
                _lines[_p[0].strip()] = _p[2].strip()
    if not _lines:
        # قارئ واحد لكل البوابات — مش lines_vo.txt بالاسم.
        _d, _srcf, _e = _rt(ep)
        _lines = {str(k): v for k, v in _d.items()}
    struct = []
    bad, n = [], 0
    for r in csv.DictReader(open(np_, encoding="utf-8-sig")):
        if (r.get("kind") or "").strip().lower() == "structure":
            _ln = (r.get("line") or "").strip()
            _w = (r.get("number") or "").strip()
            _t = _lines.get(_ln, "")
            _ok = bool(_w) and _w in _t
            struct.append("سطر %s: «%s %s» — عدّ بنية الحلقة، مش رقم مصنّع%s"
                          % (_ln, _w, (r.get("unit") or "").strip(),
                             "" if _ok else " ⚠ والعدّ مش في نص السطر"))
            n += 1
            continue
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
    for _s in struct:
        print("   ~ WARN", _s)
    if bad:
        print("-- %d رقم بلا سطر في المصدر:" % len(bad))
        for b in bad:
            print("   -", b)
        sys.exit(3)
    else:
        print("-- PASS: كل رقم له سطر في sources.txt")


if __name__ == "__main__":
    main()
