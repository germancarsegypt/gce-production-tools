#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""تطابق الترقيم: `lines_vo.txt` و`beats.csv` لازم يكونوا نفس عدد السطور.

    python3 gates/check_text_parity.py <ep> [--generate]

`--generate` بيولّد `lines_vo.txt` من `beats.csv` (السطر = `line`، النص = `cap`)
لما يكون `beats.csv` هو الموجود الوحيد. **الاتجاه التاني ممنوع:** `beats.csv`
محتاج `img` و`gid`، وتوليدهم تخمين مش تحويل. والملف المتولّد بيتسجّل جنبه
`lines_vo.generated.json` (المصدر · بصمته · الوقت) — عشان يبان إنه متولّد مش أصلي.

**ليه:** الحلقة بتتنشر بصوت من ملف وترقيم من ملف تاني. لو `lines_vo` فيه ٢١ سطر
و`beats.csv` فيه ٢٠، **يبقى فيه سطر مالوش كارت أو كارت مالوش سطر** — والمشاهد
بيشوف كارت وهو بيسمع سطر تاني. ومحدش بيلاحظ لأن كل ملف لوحده سليم.

**والسطر الفاضي جوّه أي ملف = FAIL:** بيزحزح اللي بعده، فالبوابة بتسأل عن «سطر ١٨»
وتقرا سطر تاني — **وترجع PASS على سطر مش بتاعها**.

كود الخروج: ٠ متطابقين (أو ملف واحد بس موجود — والتطابق مش متقاس ومكتوب)
· ٣ عدم تطابق أو سطر فاضي · ٢ مفيش نص خالص.
"""
import csv
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def _count(path):
    """(عدد السطور, أرقام السطور الفاضية). الهيدر بتاع الـCSV مش سطر محتوى."""
    raw = open(path, encoding="utf-8").read().split("\n")
    while raw and not raw[-1].strip():
        raw.pop()
    if path.endswith(".csv") and raw:
        raw = raw[1:]          # الهيدر
    empt = [i for i, l in enumerate(raw, 1) if not l.strip()]
    return len([l for l in raw if l.strip()]), empt


def _generate_from_beats(ep, bt, lv):
    """beats.csv → lines_vo.txt. تحويل ميكانيكي: السطر رقمه `line` ونصه `cap`.

    بيرجّع وصف اللي اتكتب، أو None لو المصدر مش صالح للتوليد. الملف المتولّد
    بيتسجّل جنبه مصدره وبصمته — **التوليد من مصدر مش موثوق أسوأ من الغياب، لأنه
    بيخلي الغياب يبان كأنه دليل.**
    """
    rows = list(csv.DictReader(open(bt, encoding="utf-8-sig")))
    if not rows or "cap" not in (rows[0] or {}):
        return None
    texts, bad = {}, 0
    for r in rows:
        n = (r.get("line") or "").strip()
        t = (r.get("cap") or "").strip()
        if not n.isdigit() or not t:
            bad += 1
            continue
        texts[int(n)] = t
    if bad or not texts:
        return None
    n_max = max(texts)
    if sorted(texts) != list(range(1, n_max + 1)):
        return None          # فيه فجوة في الترقيم — مش توليد، ده تخمين
    with open(lv, "w", encoding="utf-8") as f:
        for i in range(1, n_max + 1):
            f.write(texts[i] + "\n")
    sha = hashlib.sha256(open(bt, "rb").read()).hexdigest()
    json.dump({"generated_from": "beats.csv", "source_sha256": sha,
               "lines": n_max, "generator": "gates/check_text_parity.py --generate"},
              open(os.path.join(ep, "lines_vo.generated.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    return "%d سطر (المصدر beats.csv · بصمته %s…)" % (n_max, sha[:12])


def main():
    a = [x for x in sys.argv[1:] if not x.startswith("-")]
    if not a:
        print("الاستخدام: check_text_parity.py <ep>")
        return 2
    ep = a[0].rstrip("/")
    name = os.path.basename(ep)
    lv = os.path.join(ep, "lines_vo.txt")
    bt = os.path.join(ep, "beats.csv")
    gen = "--generate" in sys.argv
    if gen and os.path.exists(bt) and not os.path.exists(lv):
        _g = _generate_from_beats(ep, bt, lv)
        if _g:
            print("ولّدت lines_vo.txt من beats.csv: %s" % _g)
    have = {k: p for k, p in (("lines_vo.txt", lv), ("beats.csv", bt)) if os.path.exists(p)}
    if not have:
        print("MISSING_INPUT: مفيش lines_vo.txt ولا beats.csv في %s — مفيش ترقيم يتقارن" % ep)
        return 2
    bad = []
    counts = {}
    for k, p in have.items():
        n, empt = _count(p)
        counts[k] = n
        if empt:
            bad.append("%s فيه %d سطر فاضي (أولهم سطر %d) — الترقيم مابيتوثقش"
                       % (k, len(empt), empt[0]))
    if len(have) == 2 and counts["lines_vo.txt"] != counts["beats.csv"]:
        bad.append("عدم تطابق: lines_vo.txt %d سطر · beats.csv %d سطر — سطر بلا كارت "
                   "أو كارت بلا سطر" % (counts["lines_vo.txt"], counts["beats.csv"]))
    print("== تطابق الترقيم: %s — %s" % (name, " · ".join("%s %d" % (k, v) for k, v in counts.items())))
    if bad:
        for b in bad:
            print("  FAIL %s" % b)
        print("FAIL: %d مشكلة في الترقيم" % len(bad))
        return 3
    if len(have) == 1:
        # ملف واحد بس: مفيش تطابق يتقاس. بنقوله — مش بنسميه تطابق.
        print("PASS (تطابق غير متقاس): ملف نص واحد بس موجود (%s)" % list(have)[0])
        return 0
    print("PASS: نفس عدد السطور في الملفين ومفيش سطر فاضي")
    return 0


if __name__ == "__main__":
    sys.exit(main())
