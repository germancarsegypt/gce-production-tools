#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""بوابة «اتشال»: أي رقم/نص اتشال من كارت ممنوع يرجع للكروت النهائية.

المقارنة نص بنص على card_texts.csv — مش مطابقة صور.
المصدر: removed.csv (line,value,card,reason) لو موجود، وإلا يتولّد من EPISODE.md.

    python3 gates/check_removed.py <ep> [--strict]
"""
import csv
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from check_card_line import to_latin  # noqa: E402

AR = "٠١٢٣٤٥٦٧٨٩"


def from_md(md):
    out = []
    for ln in open(md, encoding="utf-8"):
        m = re.search(r"اتشال|اتشالت|اتشيل", ln)
        if not m:
            continue
        tail = ln[m.end():]
        for t in re.findall(r"[%s]+(?:[٫.][%s]+)?" % (AR, AR), tail):
            out.append((t, "", ln.strip()[:60]))
    return out


def main():
    ep = sys.argv[1].rstrip("/")
    strict = "--strict" in sys.argv
    rc_path = os.path.join(ep, "removed.csv")
    md = os.path.join(ep, "EPISODE.md")
    if os.path.exists(rc_path):
        rows = [(r.get("value") or "", r.get("card") or "", r.get("reason") or "")
                for r in csv.DictReader(open(rc_path, encoding="utf-8-sig"))]
        src = "removed.csv"
    elif os.path.exists(md):
        rows = from_md(md)
        src = "EPISODE.md"
    else:
        # مفيش سجل إزالة = مفيش قرار إزالة يتأكد. مش فشل — البوابة مش بتطلب
        # ملف مش موجود في الحلقة (قرار الأب: بوابة بتطلب ملف ناقص = خط واقف).
        print("PASS (بلا قرارات): مفيش removed.csv ولا EPISODE.md — الحلقة مسجّلتش أي إزالة")
        sys.exit(0)
        return
    if not rows:
        print("== «اتشال»: مفيش قرارات إزالة")
        return
    ct = os.path.join(ep, "card_texts.csv")
    if not os.path.exists(ct):
        print("-- FAIL: مفيش card_texts.csv — البوابة مش ممكن تشتغل")
        sys.exit(3)
    cards = {r["gid"]: (r.get("text") or "") for r in csv.DictReader(open(ct, encoding="utf-8-sig"))}
    all_txt = " ".join(cards.values())
    bad = []
    print("== بوابة «اتشال»: %s (%d قرار من %s · %d كارت)" % (ep, len(rows), src, len(cards)))
    for val, card, why in rows:
        v = to_latin(val or "").strip()
        if not v:
            continue
        pool = cards.get(card, "") if card in cards else all_txt
        hit = re.search(r"(?<![\d])" + re.escape(v) + r"(?![\d])", to_latin(pool))
        flag = "FAIL" if hit else "ok  "
        if hit:
            bad.append("«%s» رجع في الكارت %s" % (v, card or "—"))
        print("  %s %-8s %s" % (flag, v, (card or "كل الكروت")))
    if bad:
        print("-- %d مشكلة:" % len(bad))
        for b in bad:
            print("   -", b)
        sys.exit(3)
    else:
        print("-- PASS: مفيش رقم اتشال رجع للكروت")


if __name__ == "__main__":
    main()
