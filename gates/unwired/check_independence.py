#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""بوابة عدم التبعية — أي وصف/عنوان بيذكر براند لازم معاه سطر استقلال.

    python3 gates/check_independence.py <ep> [--strict]

القاعدة (الأب، ٢٨/١٢): «كل وصف فيه كلمة مرسيدس أو اسم براند لازم يبقى معاه سطر
إن القناة مستقلة ومش تابعة للصانع.»

بيقرا: <ep>/description.txt و<ep>/METADATA.md (لو موجودين).
FAIL لو:
  ١) مفيش وصف خالص (صفر عنصر = FAIL، مش PASS).
  ٢) البراند مذكور ومفيش سطر استقلال.
PASS لو مفيش براند أصلًا (ومطبوع إنه مفحوص)، أو البراند + سطر الاستقلال موجودين.
"""
import os
import re
import sys

BRANDS = [
    "مرسيدس", "mercedes", "بنز", "بي إم دبليو", "bmw", "أودي", "اودي", "audi",
    "فولكس", "volkswagen", "بورش", "porsche", "أوبل", "opel", "سيات", "seat",
    "سكودا", "skoda", "مايباخ", "maybach", "أم جي", "amg",
]

# سطر الاستقلال: أي صياغة بتقول إن القناة مستقلة/مش تابعة. الصياغة النهائية بتتأكد من الأب.
INDEP = [
    r"مستقل", r"مش تابع", r"غير تابع", r"ليست تابع", r"ليس تابع",
    r"not affiliated", r"unofficial", r"independent",
]


def texts(ep):
    """الوصف المنشور هو اللي بيتفحص. METADATA.md بديل بس لو مفيش وصف."""
    for name in ("description.txt", "METADATA.md"):
        p = os.path.join(ep, name)
        if os.path.exists(p):
            return [(name, open(p, encoding="utf-8").read())]
    return []


def main():
    a = sys.argv[1:]
    if not a:
        print("الاستخدام: check_independence.py <ep> [--strict]")
        sys.exit(2)
    ep = a[0].rstrip("/")
    strict = "--strict" in a
    docs = texts(ep)
    if not docs:
        print("== بوابة عدم التبعية: %s — FAIL: مفيش description.txt ولا METADATA.md" % os.path.basename(ep))
        sys.exit(1)
    low_indep = [re.compile(p, re.I) for p in INDEP]
    checked, problems = 0, []
    for name, body in docs:
        checked += 1
        flat = re.sub(r"\s+", " ", body)
        hits = sorted({b for b in BRANDS if b.lower() in flat.lower()})
        has_indep = any(p.search(flat) for p in low_indep)
        if hits and not has_indep:
            problems.append("%s: البراند مذكور (%s) ومفيش سطر استقلال" % (name, " · ".join(hits)))
        else:
            print("   %s: براند %s · سطر استقلال %s" % (name, ("·".join(hits) or "مفيش"), "أيوه" if has_indep else "مش محتاج"))
    if checked == 0:
        print("== بوابة عدم التبعية: %s — FAIL: صفر مستند مفحوص" % os.path.basename(ep))
        sys.exit(1)
    print("== بوابة عدم التبعية: %s — %d مستند مفحوص" % (os.path.basename(ep), checked))
    for p in problems:
        print("   -", p)
    if problems:
        sys.exit(1)
        print("-- %d مشكلة" % len(problems))
        return
    print("-- PASS: كل وصف فيه براند معاه سطر استقلال")


if __name__ == "__main__":
    main()
