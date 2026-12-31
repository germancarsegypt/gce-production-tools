#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""read_lines — القارئ الوحيد لنص الحلقة. ممنوع أي بوابة تفتح ملف نص بنفسها.

**السبب (٣١ ديسمبر):** ٦٨ من ٨٠ مجلد فيهم نصهم في ملف غير `lines_vo.txt`. كل
بوابة كانت بتدوّر على `lines_vo.txt` بالاسم كانت بتعدّي على ٨٥٪ من الحلقات
**وهي مش شايفة نصها** — PASS على لا حاجة.

الترتيب: `lines_vo.txt` → `lines.txt` → `script.txt` → `beats.csv` (عمود `cap`).
**مفيش نص في أي ملف = FAIL، مش SKIP.**

    from read_lines import read_lines, read_texts
    lines, src, err = read_lines(ep)     # list · اسم الملف · سبب الفشل
    texts, src, err = read_texts(ep)     # dict {رقم السطر: نص}

**و`script.txt` بيتقرا بصيغه التلاتة** — `N|vo|text` · `N. النص` · نص عادي سطر
لكل جملة. القارئ اللي بيرجّع السطر الخام `1|vo|نص` بيقيس حاجة تانية خالص.
"""
import csv
import os

ORDER = ("lines_vo.txt", "lines.txt", "script.txt")


def _plain(path):
    return [l.strip() for l in open(path, encoding="utf-8").read().split("\n")
            if l.strip() and not l.strip().startswith("#")]


def _script(path):
    """الصيغ التلاتة. المرقّم له الأولوية؛ ولو مفيش ولا سطر مرقّم كل سطر = سطر."""
    out = {}
    raw = _plain(path)
    for ln in raw:
        parts = ln.split("|")
        if len(parts) >= 3 and parts[0].strip().isdigit():
            out[int(parts[0].strip())] = parts[2].strip()
            continue
        if "|" in ln:
            continue
        head, sep, rest = ln.partition(". ")
        if sep and head.strip().isdigit() and rest.strip():
            out[int(head.strip())] = rest.strip()
    if out:
        return out
    return {i: t for i, t in enumerate(raw, 1)}


def _beats(path):
    rows = list(csv.DictReader(open(path, encoding="utf-8-sig")))
    out = {}
    for i, r in enumerate(rows, 1):
        t = (r.get("cap") or "").strip()
        if t:
            out[i] = t
    return out


def read_texts(ep):
    """(dict {رقم: نص}, source, err) — للبوابات اللي بتسأل عن سطر برقمه."""
    ep = (ep or "").rstrip("/")
    for fn in ORDER:
        p = os.path.join(ep, fn)
        if not os.path.exists(p):
            continue
        d = _script(p) if fn == "script.txt" else {i: t for i, t in enumerate(_plain(p), 1)}
        if d:
            return d, fn, None
    p = os.path.join(ep, "beats.csv")
    if os.path.exists(p):
        d = _beats(p)
        if d:
            return d, "beats.csv:cap", None
    return {}, None, "مفيش نص في أي ملف (lines_vo/lines/script/beats.cap) — عطل مش SKIP"


def read_lines(ep):
    """(lines, source, err) — السطر n في الفهرس n-1."""
    d, src, err = read_texts(ep)
    if err:
        return None, None, err
    n = max(d)
    return [d.get(i, "") for i in range(1, n + 1)], src, None


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("usage: read_lines.py <ep>")
        sys.exit(2)
    ls, src, err = read_lines(sys.argv[1].rstrip("/"))
    if err:
        print("FAIL: " + err)
        sys.exit(3)
    print("%d سطر من %s" % (len(ls), src))
