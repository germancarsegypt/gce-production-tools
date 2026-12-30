#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_card_map — كل كارت لازم يكون على سطره، والجدول يتطبع مع كل تشغيل.

عيب ٣٠/١٢: السطر اللي بياخد صورة مكانش بياخد كارت، لكن ترقيم الكروت كان بيكمل
من غير ما يقف — فكل كارت بعد أول سطر بصورة بيتزحلق سطر، وكل صورة زيادة بتزوّد
الإزاحة واحد. النتيجة: كارت السطر ٢ فيه كلام السطر ٣، وكارت ٣ فيه كلام ٤…

القاعدة اللي بتمنع الرجوع: الكارت يتسمّى برقم سطره (c07 = كارت السطر ٧)، و
`card_texts.csv` فيه عمود `line` صريح. البوابة بتقارن الاتنين وتطبع الجدول.

    python3 gates/check_card_map.py <ep>

rc=0 سليم · rc=3 كارت على سطر غلط · rc=2 MISSING_INPUT
"""
import csv
import os
import re
import sys

STOP = {"في", "من", "على", "ال", "و", "بس", "ده", "دي", "مع", "عن", "إن", "ان",
        "ما", "لا", "هو", "هي", "بقى", "كان", "إيه", "ايه", "كل", "أو", "او"}


def toks(t):
    return {w for w in re.findall(r"[\w\u0600-\u06FF]+", t or "")
            if len(w) > 2 and w not in STOP}


def main(argv):
    if len(argv) < 2:
        print("usage: check_card_map.py <ep>")
        return 2
    ep = argv[1].rstrip("/")
    bt = os.path.join(ep, "beats.csv")
    ct = os.path.join(ep, "card_texts.csv")
    lt = os.path.join(ep, "lines.txt")
    if not (os.path.exists(bt) and os.path.exists(ct)):
        print("MISSING_INPUT: محتاج beats.csv و card_texts.csv")
        return 2
    beats = list(csv.DictReader(open(bt, encoding="utf-8-sig")))
    cards = list(csv.DictReader(open(ct, encoding="utf-8-sig")))
    lines = [l.strip() for l in open(lt, encoding="utf-8")] if os.path.exists(lt) else []
    has_line = "line" in (cards[0].keys() if cards else [])
    by_gid = {r["gid"]: r for r in cards}
    bad, rows = [], []
    print("%-3s %-5s %-30s %-30s %s" % ("#", "كارته", "السطر", "الكارت", "الحكم"))
    for b in beats:
        i = int(b["line"])
        g = (b.get("gid") or "").strip()
        r = by_gid.get(g)
        if not r:
            rows.append((i, g, "", "", "بلا كارت"))
            print("%-3d %-5s %-30s %-30s %s" % (i, g or "-", " ".join((lines[i-1] if i-1 < len(lines) else "").split()[:4]), "—", "بلا كارت"))
            continue
        txt = (r.get("text") or "").strip()
        declared = (r.get("line") or "").strip()
        T = toks(txt)
        L = toks(lines[i-1]) if i-1 < len(lines) else set()
        inter = len(T & L)
        # الحكم: عمود line لو موجود، وإلا التقاطع مع سطر الكارت
        if has_line and declared and declared.isdigit():
            ok = int(declared) == i
            verdict = "سليم" if ok else "معلن لسطر %s" % declared
        else:
            ok = inter > 0
            verdict = "سليم (%d)" % inter if ok else "صفر كلمات مشتركة"
        if not ok:
            bad.append("سطر %d · %s — %s" % (i, g, verdict))
        print("%-3d %-5s %-30s %-30s %s" % (
            i, g, " ".join((lines[i-1] if i-1 < len(lines) else "").split()[:4]),
            " ".join(txt.split()[:4]) or "—", verdict))
    # بند الصورة: كل كارت في card_texts لازم يتعرض على سطر (img في beats).
    # كارت بنص وملوش صورة مستحيل يتعرض، واللي بعده بياخد مكانه — أصل إزاحة ٣٠/١٢.
    # العمود `extra` بيعرض كروت زيادة على نفس السطر — لازم يتحسب ضمن المعروض.
    shown = set()
    for b in beats:
        if (b.get("gid") or "").strip():
            shown.add(b["gid"].strip())
        for _p in (b.get("extra") or "").split(";"):
            _p = _p.strip()
            if _p:
                shown.add(os.path.splitext(os.path.basename(_p))[0])
    for r in cards:
        if r["gid"] not in shown:
            bad.append("كارت %s بنص وملوش صورة معروضة (مش في beats) — needs-fix" % r["gid"])
        elif not os.path.exists(os.path.join("/workspace/gce", "fline", "assets", os.path.basename(ep.rstrip("/")),
                                             r["gid"] + ".png")):
            bad.append("كارت %s مفيش له ملف صورة %s.png" % (r["gid"], r["gid"]))
    print("== خريطة الكروت: %s — %d كارت · %d مشكلة" % (ep, len(cards), len(bad)))
    if bad:
        for x in bad:
            print("   -", x)
        return 3
    print("-- PASS: كل كارت على سطره")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
