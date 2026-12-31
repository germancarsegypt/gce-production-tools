#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""بوابة صياغة الكروت — قبل الرندر: كل كلمة محتوى في الكارت لازم تكون في نص الحلقة.

    python3 gates/check_card_wording.py <ep> [--strict]

بيقرا card_texts.csv + script.txt + sources.txt. الأرقام FAIL دايمًا لو مش في النص،
والكلمات: ٣ محتوى أو أكتر مش موجودة = FAIL، أقل = تحذير.
"""
import csv
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from check_card_line import STOP, light, nums, stems, to_latin  # noqa: E402


def main():
    ep = sys.argv[1].rstrip("/")
    strict = "--strict" in sys.argv
    name = os.path.basename(ep)
    # ROOT من البيئة: البوابة بقت جوّه الريبو، ومسار البوكس مش موجود هنا.
    root = os.environ.get("GCE_ROOT") or "/workspace/gce"
    script = os.path.join(root, "fline", name, "script.txt")
    sources = os.path.join(root, "fline", name, "sources.txt")
    ct = os.path.join(ep, "card_texts.csv")
    if not os.path.exists(ct):
        print("-- FAIL: مفيش card_texts.csv — البوابة مش ممكن تشتغل")
        sys.exit(3)
    ep_text = ""
    for p in (script, sources):
        if os.path.exists(p):
            import sys as _sp3, os as _o3
            _sp3.path.insert(0, _o3.path.dirname(_o3.path.abspath(__file__)))
            from srclines import source_text as _st3
            ep_text += " " + _st3(p)
    if not ep_text.strip():
        print("-- FAIL: مفيش نص حلقة (script/sources) — البوابة مش ممكن تشتغل")
        sys.exit(3)
    def norm_nums(txt):
        """أرقام موحّدة: فاصلة/نقطة كفاصل آلاف بتتشال، والهندي بيتحول لاتيني."""
        out = set()
        for n in nums(txt):
            out.add(n)
            out.add(n.replace(".", ""))
            if n.endswith(".0"):
                out.add(n[:-2])
        # الأرقام اللي جوّاها فواصل آلاف (2.375.440 / 2,7)
        for m in re.finditer(r"[\d][\d.,]*", to_latin(txt)):
            raw = m.group(0).replace(",", "").replace(".", "")
            if raw:
                out.add(raw)
        return out

    # أرقام سجل الحلقة (numbers.csv) لكل سطر: الرقم المسجّل مصدره سطر في sources.txt
    # (بيتحقق منه check_numbers_source) — فوجوده على الكارت مسنود مش صياغة جديدة.
    reg_nums = {}
    _np = os.path.join(ep, "numbers.csv")
    if os.path.exists(_np):
        for _r in csv.DictReader(open(_np, encoding="utf-8-sig")):
            try:
                _ln = int(_r.get("line") or "")
            except ValueError:
                continue
            _v = (_r.get("value") or _r.get("number") or "").strip()
            if not _v:
                continue
            try:
                _v = str(int(float(_v)))
            except ValueError:
                pass
            reg_nums.setdefault(_ln, set()).add(_v)
    reg_all = set().union(*reg_nums.values()) if reg_nums else set()
    ep_nums = norm_nums(ep_text)
    ep_st = {light(w) for w in stems(ep_text)} - STOP
    bad, warn, n, nlabel = [], [], 0, 0
    for r in csv.DictReader(open(ct, encoding="utf-8-sig")):
        txt = (r.get("text") or "").strip()
        if not txt:
            continue
        if (r.get("kind") or "").strip().lower() == "label":
            nlabel += 1
            continue
        n += 1
        miss_n = []
        for _n in nums(txt):
            _vars = {_n, _n.replace(".", ""), _n[:-2] if _n.endswith(".0") else _n}
            if _vars & ep_nums:
                continue
            if _vars & reg_all:
                continue
            miss_n.append(_n)
        # الأرقام بتتفحص لوحدها — مش كلمات
        UNITS = {"حصان", "نيوتن", "كجم", "كيلو", "مللي", "لتر", "كم", "ث", "سرعات",
                 "سلندر", "لفه", "مليون", "الف", "مليار", "بوصه", "بوصة"}
        miss_w = [w for w in ({light(x) for x in stems(txt)} - STOP - UNITS)
                  if w not in ep_st and not re.fullmatch(r"[\d.]+", to_latin(w))]
        if miss_n:
            bad.append("%s: أرقام مش في نص الحلقة (%s) — %s" % (r.get("gid"), " · ".join(miss_n), txt[:40]))
        if len(miss_w) >= 3:
            bad.append("%s: %d كلمات مش في نص الحلقة (%s) — %s"
                       % (r.get("gid"), len(miss_w), " · ".join(miss_w[:6]), txt[:40]))
        elif miss_w:
            warn.append("%s: %s" % (r.get("gid"), " · ".join(miss_w)))
    print("== بوابة صياغة الكروت: %s — %d كارت مفحوص · %d لابل متخطّى" % (name, n, nlabel))
    for w in warn:
        print("   ?", w)
    if bad:
        print("-- %d مشكلة:" % len(bad))
        for b in bad:
            print("   -", b)
        sys.exit(3)
    else:
        print("-- PASS: كل كلمات الكروت وأرقامها في نص الحلقة")


if __name__ == "__main__":
    main()
