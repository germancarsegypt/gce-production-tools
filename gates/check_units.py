#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""بوابة الرقم/الوحدة — كل رقم على كارت لازم يطابق سجل أرقام الحلقة.

الفكرة: «٣.٩ لتر» بدل «٣.٩ ث» بيبان شكلًا سليم (رقم + وحدة)، فمفيش بوابة
شكل بتمسكه. البوابة دي بتقارن كل (رقم، وحدة) على الكارت بـ numbers.csv
اللي فيه الأرقام المتحقَّق منها من مصدر الصانع لكل سطر.

قواعد:
  - أي (رقم، وحدة) على الكارت مش موجود في numbers.csv لنفس السطر → رفض.
  - أي رقم على الكارت من غير وحدة معروفة (ومش سنة/نسبة/سعر) → تحذير.
  - أي سطر في numbers.csv رقمه مش ظاهر على كارت سطره → تحذير (رقم ضايع).

الاستخدام: python3 gates/check_units.py queue_v6/s100 [--strict]
"""
import csv
import os
import re
import sys

AR = "\u0660-\u0669"
UNITS = ["كم/س", "كجم", "حصان", "نيوتن", "لتر", "مللي", "سرعات", "سلندر", "ث", "لفة", "٪"]
SKIP = {"سنة", "مم"}

# تحويلات مسجّلة: (من, إلى) -> معامل
CONV = {
    ("lb-ft", "نيوتن"): 1.35582,
    ("نيوتن", "lb-ft"): 0.73756,
    ("hp", "حصان"): 1.0,
    ("حصان", "hp"): 1.0,
    ("kW", "حصان"): 1.34102,
    ("حصان", "kW"): 0.7457,
    ("lb", "كجم"): 0.453592,
    ("كجم", "lb"): 2.20462,
    ("mph", "كم/س"): 1.609344,
    ("كم/س", "mph"): 0.621371,
}
# إشارات الوحدة زي ما بتتكتب في نص المصدر
SRCUNIT = [
    ("lb-ft", "lb-ft"), ("lb·ft", "lb-ft"), ("lb ft", "lb-ft"), ("lbs-ft", "lb-ft"),
    ("Nm", "نيوتن"), ("N·m", "نيوتن"), ("kW", "kW"), ("hp", "hp"),
    ("rpm", "لفة"), ("cc", "مللي"), ("liter", "لتر"), ("litre", "لتر"), ("L ", "لتر"),
]


def tonum(s):
    s = s.replace("٫", ".").replace(",", "").replace("٬", "")
    return float("".join(str(ord(c) - 0x0660) if c in "٠١٢٣٤٥٦٧٨٩" else c for c in s))


def pairs(text):
    out = []
    for m in re.finditer(r"([٠-٩]+(?:[٫٬.,][٠-٩]+)*)\s*([^\s٠-٩]{0,8})", text or ""):
        raw, unit = m.group(1), (m.group(2) or "").strip("،.:«»")
        unit = next((u for u in UNITS if unit.startswith(u)), unit)
        out.append((raw, unit))
    return out


def main():
    ep = sys.argv[1].rstrip("/")
    strict = "--strict" in sys.argv
    np_ = os.path.join(ep, "numbers.csv")
    ct = os.path.join(ep, "card_texts.csv")
    bt = os.path.join(ep, "beats.csv")
    if not os.path.exists(np_):
        print("FAIL: مفيش numbers.csv في %s — البوابة مش ممكن تشتغل" % ep); sys.exit(3)
        sys.exit(3)
        return
    # سكيما numbers.csv اتوسّعت: القديمة line,value,unit والجديدة line,card,number,unit,text
    known = {}
    bad = []
    for r in csv.DictReader(open(np_, encoding="utf-8-sig")):
        try:
            ln = int(r.get("line") or "")
        except ValueError:
            continue
        row = known.setdefault(ln, set())
        unit_col = (r.get("unit") or "").strip()
        val = (r.get("value") or r.get("number") or "").strip()
        src = (r.get("source") or "").strip()
        conv = (r.get("converted_from") or "").strip()
        if val:
            try:
                row.add((round(tonum(val), 2), unit_col))
            except ValueError:
                pass
        for raw, u in pairs(r.get("text")):
            try:
                row.add((round(tonum(raw), 2), u))
            except ValueError:
                pass
        if not val:
            continue
        try:
            shown = tonum(val)
        except ValueError:
            continue
        if conv:
            # تحويل مسجّل: لازم المعامل معروف والحساب صح
            m = re.match(r"\s*([0-9]+(?:\.[0-9]+)?)\s*([A-Za-z·/ -]+?)\s*$", conv)
            if not m:
                bad.append("سطر %d: converted_from مش مقروء «%s»" % (ln, conv))
                continue
            oval, ou = float(m.group(1)), m.group(2).strip()
            f = CONV.get((ou, unit_col))
            if f is None:
                bad.append("سطر %d: تحويل مش معروف %s -> %s" % (ln, ou, unit_col or "-"))
                continue
            exp = oval * f
            if abs(exp - shown) > max(1.0, exp * 0.01):
                bad.append("سطر %d: %s %s مش ناتج تحويل %s %s (المتوقع %.1f)"
                           % (ln, val, unit_col, conv, "", exp))
        elif src:
            # مفيش تحويل مسجّل: وحدة السجل لازم تطابق الوحدة اللي في نص المصدر
            for mm in re.finditer(re.escape(val.split(".")[0]), src):
                tail = src[mm.end():mm.end() + 10].lstrip()
                for tok, u in SRCUNIT:
                    if tail.startswith(tok):
                        if unit_col in ("", "عدد", "مارك"):
                            break
                        if CONV.get((u, unit_col)) not in (None, 1.0):
                            bad.append("سطر %d: السجل بيقول «%s %s» والمصدر بيقول %s — تحويل مش مسجّل"
                                       % (ln, val, unit_col, u))
                        break
    texts = {r["gid"]: r for r in csv.DictReader(open(ct, encoding="utf-8-sig"))} if os.path.exists(ct) else {}
    g2line = {}
    if os.path.exists(bt):
        for r in csv.DictReader(open(bt, encoding="utf-8-sig")):
            gid = (r.get("gid") or "").strip() or \
                os.path.splitext(os.path.basename((r.get("img") or "").strip()))[0]
            g2line[gid] = int(r["line"])

    warn = []
    print("== بوابة الرقم/الوحدة: %s (%d سطر مسجّل)" % (ep, len(known)))
    for gid, row in texts.items():
        line = g2line.get(gid)
        if line is None:
            continue
        for raw, unit in pairs(row.get("text")):
            val = round(tonum(raw), 2)
            if unit in SKIP:
                continue
            if (val, unit) in known.get(line, set()):
                continue
            if unit and unit in UNITS:
                bad.append("سطر %d: «%s %s» مش في سجل الأرقام" % (line, raw, unit))
            else:
                warn.append("سطر %d: رقم «%s» من غير وحدة معروفة (%s)" % (line, raw, unit or "-"))
    for line, vals in known.items():
        for val, unit in vals:
            loose = unit in ("عدد", "سنة", "مارك")
            hit = any(g2line.get(g) == line and any(abs(tonum(r) - val) < 0.01 and (u == unit or loose)
                      for r, u in pairs(texts[g]["text"])) for g in texts)
            if not hit:
                warn.append("سطر %d: الرقم %s %s مش ظاهر على الكارت" % (line, val, unit))

    checked = sum(1 for g in texts if g2line.get(g) is not None)
    if checked == 0:
        print("WARN — صفر كارت اتفحص (مفيش gid مطابق بين card_texts.csv وbeats.csv). البوابة مش بتقول PASS.")
        return
    for w in warn:
        print("   ?", w)
    if bad:
        print("-- %d مخالفة:" % len(bad))
        for b in bad:
            print("   -", b)
        sys.exit(3)
    else:
        print("-- PASS: كل رقم على الكارت بوحدته الصح")


if __name__ == "__main__":
    main()
