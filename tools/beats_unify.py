#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""توحيد شكل `beats.csv`: الفاصل يتكتب صريح، من غير ما يتغيّر أي توقيت.

**المشكلة:** `beats.csv` بشكلين. الحلقات الأحدث فيها عمود `gap_after`، والقديمة
(زي ep99) مالهاش. الرندرر بيعوّض الغياب بثابت في الكود:
`float(b.get("gap_after") or GAP)` — يعني التوقيت الحقيقي مش مكتوب في الجدول،
ومحدش يقرا الجدول يعرف الفاصل. **والصفر:** `or` بتحوّل `0` لغياب، فسطر فاصله
صفر بياخد `0.6`.

**الحل (قرار ٣١ ديسمبر):** وحّد الشكل، بس **من غير ما تغيّر أي توقيت**. أي جدول
بالشكل القديم بيتكتب فيه `gap_after` صريح **بنفس القيمة اللي الكود كان بينفّذها**.
نفس السلوك، مكتوب.

    python3 tools/beats_unify.py queue/ep99/beats.csv           # فحص
    python3 tools/beats_unify.py queue/ep99/beats.csv --write    # كتابة

كود الخروج: 0 الشكل موحّد · 3 محتاج توحيد أو فيه خلية فاضية · 1 خطأ.

**الترتيب المهم:** التوحيد الأول، وبعدها يتصلّح `or` لـ`is None` في الرندرر.
لو العكس، كل حلقة بشكل قديم هتوقف — وده مش غلط، بس مش دلوقتي.
"""
import argparse
import csv
import io
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
GAP_COL = "gap_after"


def renderer_gap(renderer=None):
    """الفاصل اللي الرندرر بينفّذه فعلاً — بيتقرا من مصدره، مش مكتوب هنا تاني.

    رقمين لنفس الحاجة أسوأ من مفيش رقم: لو الرندرر اتغيّر والتوحيد فضل على 0.6،
    الجدول هيبقى بيقول حاجة والكود بينفّذ حاجة.
    """
    p = renderer or os.path.join(ROOT, "render_short.py")
    if not os.path.exists(p):
        sys.stderr.write("مفيش %s — مش عارف الفاصل اللي بينفّذ، ومش هخمّن\n" % p)
        raise SystemExit(2)
    s = io.open(p, encoding="utf-8").read()
    m = re.search(r"^LEAD,\s*GAP,\s*TAIL\s*=\s*([0-9.]+)\s*,\s*([0-9.]+)\s*,\s*([0-9.]+)",
                  s, re.M)
    if not m:
        sys.stderr.write("مش لاقي سطر LEAD/GAP/TAIL في %s — مش هخمّن الفاصل\n" % p)
        raise SystemExit(2)
    return float(m.group(2)), float(m.group(1)), float(m.group(3))


def load(path):
    rows = list(csv.DictReader(io.open(path, encoding="utf-8-sig")))
    if not rows:
        sys.stderr.write("الجدول فاضي: %s\n" % path)
        raise SystemExit(2)
    return rows, list(rows[0].keys())


def effective(rows, gap_default):
    """الفاصل اللي الرندرر بينفّذه لكل سطر — نفس تعبير الكود بالحرف."""
    out = []
    for r in rows:
        v = (r.get(GAP_COL) or "").strip()
        out.append(float(v) if v else gap_default)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--gap", type=float, default=None,
                    help="افتراضي: الفاصل من render_short.py نفسه")
    ap.add_argument("--renderer", default=None)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    gap, lead, tail = renderer_gap(a.renderer)
    if a.gap is not None:
        gap = a.gap
    rows, cols = load(a.path)
    before = effective(rows, gap)
    res = {"path": a.path, "rows": len(rows), "cols": cols, "gap": gap,
           "lead": lead, "tail": tail}

    if GAP_COL in cols:
        empty = [i + 1 for i, r in enumerate(rows) if not (r.get(GAP_COL) or "").strip()]
        if empty:
            # خلية فاضية = «مش عارف»، و`or` بتحولها لثابت. ممنوع تتساب.
            print("FAIL: %d سطر فيهم %s فاضي (%s) — الفاضي مش صفر، والفاضي مش ثابت"
                  % (len(empty), GAP_COL, ", ".join(map(str, empty[:6]))))
            return 3
        zeros = sum(1 for r in rows if (r.get(GAP_COL) or "").strip() in ("0", "0.0"))
        print("OK: الشكل موحّد — %d سطر · %s موجود · %d سطر فاصله صفر (قيمة، مش غياب)"
              % (len(rows), GAP_COL, zeros))
        return 0

    # شكل قديم: الفاصل بينفّذ من الكود.
    if not a.write:
        print("FAIL: مفيش عمود %s — الفاصل بينفّذ من ثابت في الكود (%.2f) ومش مكتوب "
              "في الجدول. شغّل --write عشان يتكتب بنفس القيمة." % (GAP_COL, gap))
        return 3
    cols2 = list(cols) + [GAP_COL]
    tmp = a.path + ".tmp"
    with io.open(tmp, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols2, lineterminator="\n")
        w.writeheader()
        for r in rows:
            r2 = dict(r)
            r2[GAP_COL] = "%.2f" % gap
            w.writerow(r2)
    rows2, cols_after = load(tmp)
    # التحقق: كل خلية تانية زي ما هي، والفاصل المنفّذ زي ما هو.
    for i, (x, y) in enumerate(zip(rows, rows2)):
        for c in cols:
            if (x.get(c) or "") != (y.get(c) or ""):
                os.remove(tmp)
                sys.stderr.write("سطر %d عمود %s اتغيّر — وقفت\n" % (i + 1, c))
                raise SystemExit(3)
    after = effective(rows2, gap)
    if after != before:
        os.remove(tmp)
        sys.stderr.write("الفاصل المنفّذ اتغيّر بعد الكتابة — وقفت\n")
        raise SystemExit(3)
    os.replace(tmp, a.path)
    print("اتكتب: %s · %d سطر · %s = %.2f صريح · الفاصل المنفّذ زي ما هو (%.2f × %d)"
          % (a.path, len(rows2), GAP_COL, gap, gap, len(after)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
