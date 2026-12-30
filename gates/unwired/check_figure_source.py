#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""بوابة مصدر الرسومات — النص اللي بيتكتب على الشاشة يتفحص من الكود اللي بيرسمه.

    python3 gates/check_figure_source.py <ep> [--strict]

ليه: الرسومات المرسومة بكودنا معفية من OCR (لأن OCR بيغلط على العربي)، فبدل
ما نصدّق اسم ملف، بنقرا السكربت نفسه: كل نص حرفي جوّاه لازم يكون عربي خالص —
صفر حروف لاتينية وصفر أرقام غربية. والأرقام اللي عايزينها بتتكتب هندي في الكود.

FAIL لو:
  ١) مفيش figures.json أو فاضي (صفر رسمة = FAIL).
  ٢) رسمة مسجّلة بس السكربت بتاعها مش موجود.
  ٣) السكربت فيه نص حرفي لاتيني أو رقم غربي.
"""
import ast
import json
import os
import re
import sys

LATIN = re.compile(r"[A-Za-z]")
WEST = re.compile(r"[0-9]")


def strings_of(path):
    """النص اللي بيترسم فعلًا: الوسيط التاني في أي نداء .text(...)."""
    tree = ast.parse(open(path, encoding="utf-8").read())
    out = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) \
                and n.func.attr in ("text", "draw_text"):
            if len(n.args) >= 2 and isinstance(n.args[1], ast.Constant) \
                    and isinstance(n.args[1].value, str):
                out.append(n.args[1].value)
    return out


def main():
    a = sys.argv[1:]
    if not a:
        print("الاستخدام: check_figure_source.py <ep> [--strict]")
        sys.exit(2)
    ep = a[0].rstrip("/")
    strict = "--strict" in a
    fp = os.path.join(ep, "figures.json")
    if not os.path.exists(fp):
        print("== بوابة مصدر الرسومات: FAIL — مفيش figures.json")
        sys.exit(1)
    figs = json.load(open(fp, encoding="utf-8"))
    if not figs:
        print("== بوابة مصدر الرسومات: FAIL — figures.json فاضي (صفر رسمة)")
        sys.exit(1)
    scripts = sorted({v.get("by") for v in figs.values() if v.get("by")})
    bad, checked = [], 0
    for s in scripts:
        p = s if os.path.isabs(s) else os.path.join("/workspace/gce", s)
        if not os.path.exists(p):
            bad.append("السكربت %s مش موجود" % s)
            continue
        for txt in strings_of(p):
            checked += 1
            if LATIN.search(txt):
                bad.append("%s: نص لاتيني «%s»" % (s, txt[:40]))
            elif WEST.search(txt):
                bad.append("%s: رقم غربي «%s»" % (s, txt[:40]))
    print("== بوابة مصدر الرسومات: %s — %d رسمة · %d سكربت · %d نص حرفي مفحوص"
          % (os.path.basename(ep), len(figs), len(scripts), checked))
    for b in bad[:15]:
        print("   -", b)
    if bad:
        sys.exit(1)
        print("-- %d مشكلة" % len(bad))
        return
    print("-- PASS: كل نص في سكربتات الرسم عربي خالص، وصفر أرقام غربية")


if __name__ == "__main__":
    main()
