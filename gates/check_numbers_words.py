#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_numbers_words — الرقم اللي في السطر بالحروف = الرقم اللي في numbers.csv.

عيب ٣١/١٢: أربع حلقات كان الرقم فيها مكتوب بالحروف غلط، و`numbers.csv` فيه الرقم
الصح. البوابة القديمة كانت بتسأل «الرقم ده له مصدر؟» وبتعدّي، ومابتسألش
«الرقم اللي في السطر هو نفسه اللي في الملف؟».

بيقرا:  numbers.csv (line,value,unit,claim)  +  lines_vo.txt أو lines.txt أو beats.csv
الحكم: كل صف في numbers.csv لازم الرقم الملفوظ في سطره يساوي `value`.

    python3 gates/check_numbers_words.py <ep>
rc=0 سليم · rc=3 تعارض · rc=2 مدخل ناقص
"""
import csv
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from read_lines import read_lines as _rl, read_texts as _rt  # noqa: E402

ONES = {"واحد": 1, "واحدة": 1, "اتنين": 2, "اثنين": 2, "تلاتة": 3, "ثلاثة": 3,
        "أربعة": 4, "اربعة": 4, "خمسة": 5, "ستة": 6, "سبعة": 7, "تمانية": 8,
        "ثمانية": 8, "تسعة": 9, "عشرة": 10, "عشر": 10}
TEENS = {"حداشر": 11, "احداشر": 11, "اتناشر": 12, "اثناشر": 12, "تلاتاشر": 13,
         "أربعتاشر": 14, "خمستاشر": 15, "ستاشر": 16, "سبعتاشر": 17, "تمانتاشر": 18,
         "تسعتاشر": 19}
TENS = {"عشرين": 20, "تلاتين": 30, "ثلاثين": 30, "أربعين": 40, "اربعين": 40,
        "خمسين": 50, "ستين": 60, "سبعين": 70, "تمانين": 80, "ثمانين": 80, "تسعين": 90}
HUND = {"مية": 100, "مائة": 100, "ميه": 100, "ميتين": 200, "مئتين": 200, "متين": 200,
        "تلتمية": 300, "تلاتمية": 300, "ثلاثمية": 300, "ربعمية": 400, "أربعمية": 400, "اربعمية": 400,
        "خمسمية": 500, "خمسماية": 500, "ستمية": 600, "ستممية": 600, "ستماية": 600, "ستميه": 600,
        "سبعمية": 700, "سبعماية": 700, "تمنمية": 800, "تمنممية": 800,
        "تمانيةمية": 800, "ثمانمية": 800, "ثمانمائة": 800, "تسعمية": 900, "تسعماية": 900}
BIG = {"ألف": 1000, "الف": 1000, "آلاف": 1000, "الاف": 1000, "ألفين": 2000,
       "الفين": 2000, "مليون": 1000000, "ملايين": 1000000}

LATIN = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
TATWEEL = "\u0640"


def _val(tok):
    for d in (BIG, HUND, TENS, TEENS, ONES):
        if tok in d:
            return d[tok]
    return None


def nums_in_line(txt):
    """كل الأرقام الملفوظة في السطر — كل مقطع أرقام لوحده.

    «والقوة كانت متين وخمسين حصان عند أربعة آلاف لفة» = [250, 4000].
    «و» الملزوقة بتتشال («وتسعة» = «تسعة»)، والكلمة اللي مش رقم بتقفل المقطع.
    """
    txt = txt.translate(LATIN).replace(TATWEEL, "")
    out, cur, saw = [], 0, False
    for raw in re.findall(r"[\u0621-\u064A]+", txt):
        tok = raw[1:] if raw.startswith("و") and _val(raw[1:]) is not None else raw
        v = _val(tok)
        if v is None:
            if saw:
                out.append(cur)
            cur, saw = 0, False
            continue
        saw = True
        if v >= 1000:
            cur = (cur or 1) * v
        else:
            cur += v
    if saw:
        out.append(cur)
    return out


def line_texts(ep):
    # قارئ واحد لكل البوابات: lines_vo → lines → script → beats (عمود cap).
    lines, src, _e = _rl(ep)
    return (lines or None), src


def main(argv):
    if len(argv) < 2:
        print("usage: check_numbers_words.py <ep>")
        return 2
    ep = argv[1].rstrip("/")
    np_ = os.path.join(ep, "numbers.csv")
    if not os.path.exists(np_):
        # حلقة فيها أرقام ملفوظة ومفيش numbers.csv = مفيش حاجة نقارن بيها،
        # والبوابة كانت بتعدي على الفاضي (ep92). القاعدة: تفشل.
        _l, _src = line_texts(ep)
        if _l is None:
            print("FAIL: مفيش نص للحلقة %s في أي ملف — مفيش numbers.csv ومفيش نص أقراه" % ep)
            return 3
        _hits = sum(1 for t in _l if nums_in_line(t))
        if _hits:
            print("FAIL: %d سطر فيه رقم ملفوظ ومفيش numbers.csv — مفيش حاجة تتقارن بيها (%s)"
                  % (_hits, _src))
            return 3
        print("N/A — مفيش numbers.csv ومفيش أرقام ملفوظة في النص")
        return 0
    rows = list(csv.DictReader(open(np_, encoding="utf-8-sig")))
    if not rows:
        print("FAIL: numbers.csv فاضي — صفر صف مش PASS")
        return 3
    lines, src = line_texts(ep)
    if lines is None:
        # قبل كده: مفيش نص → N/A → PASS. حلقة بلا نص خالص كانت بتعدّي البوابة
        # وهي مش شايفة سطر واحد. «مفيش نص» عطل في الحلقة، مش إعفاء منها.
        print("FAIL: مفيش نص للحلقة %s في أي ملف (lines_vo · lines · script · beats) "
              "— مفيش حاجة أطابق عليها" % ep)
        return 3
    bad = 0
    checked = 0
    for r in rows:
        try:
            n = int(r["line"])
            val = int(str(r["value"]).translate(LATIN).replace(",", "").strip())
        except Exception:
            continue
        if not (1 <= n <= len(lines)):
            continue
        got = nums_in_line(lines[n - 1])
        if not got:
            continue
        checked += 1
        if val not in got:
            bad += 1
            print("  FAIL سطر %d: الملف %d · السطر بيقول %s — «%s»"
                  % (n, val, got, lines[n - 1][:60]))
    if checked == 0:
        print("FAIL: صفر رقم اتفحص — البوابة مش بتشوف حاجة")
        return 3
    if bad:
        print("FAIL: %d رقم بالحروف مش مطابق لـnumbers.csv (من %d)" % (bad, checked))
        return 3
    print("PASS: %d رقم بالحروف مطابق لـnumbers.csv (%s)" % (checked, src))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
