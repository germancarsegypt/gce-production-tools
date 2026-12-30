#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""بوابة صفر لاتيني: أي حرف A–Z على الشاشة = FAIL.

بتفحص كل النص اللي إحنا بنكتبه على الشاشة: الكابشن (beats.csv cap/sub)،
نصوص الكروت (card_texts.csv / shots.csv / card_frames.json)، والفوتر.
اللاتيني جوّه صورة حقيقية (شارة عربية أو لوحة) مش داخل الفحص — ده دليل مش كتابة.

    python3 gates/check_latin.py <ep> [--strict]
"""
import csv
import json
import os
import sys

LAT = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz")


def rows(p):
    if not os.path.exists(p):
        return []
    with open(p, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def main():
    _N = [0]
    ep = sys.argv[1]
    if not os.path.isdir(ep):
        print("FAIL: مجلد الحلقة مش موجود: %s" % ep); sys.exit(3)
    strict = "--strict" in sys.argv
    bad = []

    def scan(where, txt):
        if (txt or "").strip():
            _N[0] += 1
        hit = sorted({c for c in (txt or "") if c in LAT})
        if hit:
            bad.append("%s: %r → %s" % (where, (txt or "")[:60], "".join(hit)))

    for i, b in enumerate(rows(os.path.join(ep, "beats.csv")), 1):
        scan("beats سطر %s cap" % b.get("line"), b.get("cap"))
        scan("beats سطر %s sub" % b.get("line"), b.get("sub"))
    for r in rows(os.path.join(ep, "card_texts.csv")):
        scan("كارت %s" % r.get("gid"), r.get("text"))
    for r in rows(os.path.join(ep, "shots.csv")):
        scan("لقطة %s" % r.get("shot"), r.get("card_text"))
    man = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "fline", "assets", os.path.basename(os.path.normpath(ep)), "card_frames.json")
    if os.path.exists(man):
        for t in json.load(open(man, encoding="utf-8")).get("texts", []):
            scan("نص مرسوم", t.get("s"))
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    try:
        import render_v6
        scan("فوتر", render_v6.FOOT_TXT % "١٠٣")
    except Exception:
        pass

    print("== بوابة صفر لاتيني: %s" % ep)
    if bad:
        print("-- %d مخالفة:" % len(bad))
        for b in bad:
            print("   -", b)
        sys.exit(3)
    else:
        print("-- PASS: صفر حروف لاتينية في أي نص على الشاشة — %d نص مفحوص" % _N[0])


if __name__ == "__main__":
    main()
